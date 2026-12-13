package web

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net/http"
	"net/mail"
	"strings"
	"time"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/store"
)

func (s *Server) loginForm(w http.ResponseWriter, r *http.Request) {
	if _, ok := sessionOf(r); ok {
		http.Redirect(w, r, "/", http.StatusSeeOther)
		return
	}
	p := page{Title: "Sign in"}
	if ok, err := auth.AdminExists(r.Context(), s.store.R); err == nil && !ok {
		p.Error = "RSI is not set up yet. Open the setup link from the server log (docker compose logs rsi-server | grep \"setup link\")."
	}
	s.render(w, r, http.StatusOK, "login.html", p)
}

func (s *Server) login(w http.ResponseWriter, r *http.Request) {
	email := strings.ToLower(strings.TrimSpace(r.PostFormValue("email")))
	password := r.PostFormValue("password")
	ip := auth.ClientIP(r, s.cfg.TrustedProxies)
	retry := func(status int, msg string) {
		s.render(w, r, status, "login.html", page{Title: "Sign in", Error: msg, Form: map[string]string{"email": email}})
	}
	if ok, wait := s.throttle.Allow(email, ip); !ok {
		retry(http.StatusTooManyRequests, fmt.Sprintf("Too many failed sign-ins. Try again in %d seconds.", int(wait.Seconds())+1))
		return
	}
	var id int64
	var hash sql.NullString
	err := s.store.R.QueryRowContext(r.Context(), "SELECT id, password_hash FROM users WHERE email=? AND active=1", email).Scan(&id, &hash)
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		s.fail(w, "login lookup", err)
		return
	}
	ok, rehash := false, false
	if err == nil && hash.Valid {
		ok, rehash, err = s.hasher.Verify(password, hash.String)
		if err != nil {
			s.log.Warn("stored password hash unreadable", "user", id, "err", err)
		}
	} else {
		s.hasher.VerifyUnknown(password) // same work, so timing does not reveal unknown emails
	}
	if !ok {
		s.throttle.Fail(email, ip)
		retry(http.StatusUnauthorized, "Wrong email or password.")
		return
	}
	s.throttle.Succeed(email)
	if rehash {
		if h, err := s.hasher.Hash(password); err == nil {
			_, _ = s.store.W.ExecContext(r.Context(), "UPDATE users SET password_hash=? WHERE id=?", h, id)
		}
	}
	s.startSession(w, r, id)
}

// startSession always issues a new session id (no fixation) and ends the one the browser had.
func (s *Server) startSession(w http.ResponseWriter, r *http.Request, userID int64) {
	if old := auth.FromRequest(r); old != "" {
		_ = s.sessions.Delete(r.Context(), old)
	}
	raw, err := s.sessions.Create(r.Context(), userID)
	if err != nil {
		s.fail(w, "create session", err)
		return
	}
	s.sessions.SetCookie(w, raw)
	http.Redirect(w, r, "/", http.StatusSeeOther)
}

func (s *Server) logout(w http.ResponseWriter, r *http.Request) {
	if err := s.sessions.Delete(r.Context(), auth.FromRequest(r)); err != nil {
		s.fail(w, "logout", err)
		return
	}
	s.sessions.ClearCookie(w)
	http.Redirect(w, r, "/login", http.StatusSeeOther)
}

func (s *Server) setupForm(w http.ResponseWriter, r *http.Request) {
	token := r.URL.Query().Get("token")
	if !auth.TokenUsable(r.Context(), s.store.R, token, "setup", s.now()) {
		s.render(w, r, http.StatusNotFound, "setup.html", page{Title: "Set up RSI", Error: auth.ErrTokenInvalid.Error() +
			". Print a new one with: docker compose exec rsi-server /rsi-server setup-link"})
		return
	}
	s.render(w, r, http.StatusOK, "setup.html", page{Title: "Set up RSI", Form: map[string]string{"token": token}})
}

func (s *Server) setup(w http.ResponseWriter, r *http.Request) {
	f := map[string]string{"token": r.PostFormValue("token"), "name": strings.TrimSpace(r.PostFormValue("name")),
		"email": strings.ToLower(strings.TrimSpace(r.PostFormValue("email")))}
	password := r.PostFormValue("password")
	retry := func(status int, msg string) {
		s.render(w, r, status, "setup.html", page{Title: "Set up RSI", Error: msg, Form: f})
	}
	if addr, err := mail.ParseAddress(f["email"]); err != nil || addr.Address != f["email"] {
		retry(http.StatusBadRequest, "Enter a valid email address.")
		return
	}
	if f["name"] == "" || len(f["name"]) > 100 {
		retry(http.StatusBadRequest, "Enter your name (up to 100 characters).")
		return
	}
	if password != r.PostFormValue("password2") {
		retry(http.StatusBadRequest, "The two passwords differ.")
		return
	}
	if err := auth.CheckPolicy(password, f["email"]); err != nil {
		retry(http.StatusBadRequest, strings.TrimPrefix(err.Error(), auth.ErrWeakPassword.Error()+": "))
		return
	}
	hash, err := s.hasher.Hash(password)
	if err != nil {
		s.fail(w, "hash", err)
		return
	}
	id, err := s.createFirstAdmin(r, f, hash)
	if errors.Is(err, auth.ErrTokenInvalid) {
		retry(http.StatusNotFound, err.Error())
		return
	}
	if err != nil {
		s.fail(w, "setup", err)
		return
	}
	s.log.Info("first admin created", "user", id)
	s.startSession(w, r, id)
}

// createFirstAdmin consumes the setup token and inserts the admin in one transaction.
func (s *Server) createFirstAdmin(r *http.Request, f map[string]string, hash string) (int64, error) {
	ctx := r.Context()
	tx, err := s.store.W.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	if _, err := auth.ConsumeToken(ctx, tx, f["token"], "setup", s.now()); err != nil {
		return 0, err
	}
	var admins int
	if err := tx.QueryRowContext(ctx, "SELECT count(*) FROM users WHERE role='admin'").Scan(&admins); err != nil {
		return 0, err
	}
	if admins > 0 {
		return 0, auth.ErrTokenInvalid
	}
	var id int64
	err = tx.QueryRowContext(ctx, "INSERT INTO users (email, name, password_hash, role, created_at) VALUES (?, ?, ?, 'admin', ?) RETURNING id",
		f["email"], f["name"], hash, s.now().UTC().Format(store.TimeFormat)).Scan(&id)
	if err != nil {
		return 0, err
	}
	return id, tx.Commit()
}

// SetupLink makes a fresh setup token when no admin exists and returns the link ("" when an admin exists).
func SetupLink(ctx context.Context, st *store.Store, base string, now time.Time) (string, error) {
	if ok, err := auth.AdminExists(ctx, st.R); err != nil || ok {
		return "", err
	}
	raw, err := auth.NewSetupToken(ctx, st.W, now)
	if err != nil {
		return "", err
	}
	return base + "/setup?token=" + raw, nil
}
