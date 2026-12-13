package auth

import (
	"context"
	"database/sql"
	"errors"
	"net/http"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

const (
	// CookieName is the session cookie.
	CookieName = "rsi_session"
	// IdleTimeout ends a session not used for this long.
	IdleTimeout = 14 * 24 * time.Hour
	// AbsoluteTimeout ends any session this long after login.
	AbsoluteTimeout = 30 * 24 * time.Hour
	touchEvery      = time.Minute
)

// Session is a logged-in user as seen by a request.
type Session struct {
	IDHash string
	UserID int64
	CSRF   string
	Email  string
	Name   string
	Role   string
}

// Sessions creates, looks up and revokes sessions. Now is replaceable in tests.
type Sessions struct {
	W, R   *sql.DB
	Secure bool // set the cookie's Secure flag (true exactly when RSI_BASE_URL is https)
	Now    func() time.Time
}

// Create starts a session for userID and returns the raw id for the cookie.
func (s *Sessions) Create(ctx context.Context, userID int64) (string, error) {
	raw, hash := NewSecret()
	csrf, _ := NewSecret()
	ts := s.Now().UTC().Format(store.TimeFormat)
	_, err := s.W.ExecContext(ctx, "INSERT INTO sessions (id_hash, user_id, csrf, created_at, last_seen) VALUES (?, ?, ?, ?, ?)",
		hash, userID, csrf, ts, ts)
	return raw, err
}

// Lookup returns the live session for raw, or ok=false. Expired sessions are deleted; last_seen is refreshed at most once a minute.
func (s *Sessions) Lookup(ctx context.Context, raw string) (Session, bool, error) {
	if raw == "" {
		return Session{}, false, nil
	}
	var sess Session
	var created, seen string
	sess.IDHash = HashSecret(raw)
	err := s.R.QueryRowContext(ctx, "SELECT s.user_id, s.csrf, s.created_at, s.last_seen, u.email, u.name, u.role "+
		"FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.id_hash=? AND u.active=1", sess.IDHash).
		Scan(&sess.UserID, &sess.CSRF, &created, &seen, &sess.Email, &sess.Name, &sess.Role)
	if errors.Is(err, sql.ErrNoRows) {
		return Session{}, false, nil
	}
	if err != nil {
		return Session{}, false, err
	}
	now := s.Now().UTC()
	c, err1 := time.Parse(store.TimeFormat, created)
	l, err2 := time.Parse(store.TimeFormat, seen)
	if err1 != nil || err2 != nil || now.Sub(c) > AbsoluteTimeout || now.Sub(l) > IdleTimeout {
		return Session{}, false, s.delete(ctx, sess.IDHash)
	}
	if now.Sub(l) > touchEvery {
		if _, err := s.W.ExecContext(ctx, "UPDATE sessions SET last_seen=? WHERE id_hash=?", now.Format(store.TimeFormat), sess.IDHash); err != nil {
			return Session{}, false, err
		}
	}
	return sess, true, nil
}

// Delete ends the session with this raw id.
func (s *Sessions) Delete(ctx context.Context, raw string) error {
	return s.delete(ctx, HashSecret(raw))
}

func (s *Sessions) delete(ctx context.Context, hash string) error {
	_, err := s.W.ExecContext(ctx, "DELETE FROM sessions WHERE id_hash=?", hash)
	return err
}

// RevokeAll ends every session of a user (password change or reset, deactivation, role change).
func (s *Sessions) RevokeAll(ctx context.Context, userID int64) error {
	_, err := s.W.ExecContext(ctx, "DELETE FROM sessions WHERE user_id=?", userID)
	return err
}

// SetCookie writes the session cookie.
func (s *Sessions) SetCookie(w http.ResponseWriter, raw string) {
	http.SetCookie(w, &http.Cookie{Name: CookieName, Value: raw, Path: "/", HttpOnly: true, Secure: s.Secure,
		SameSite: http.SameSiteLaxMode, MaxAge: int(AbsoluteTimeout.Seconds())})
}

// ClearCookie removes the session cookie.
func (s *Sessions) ClearCookie(w http.ResponseWriter) {
	http.SetCookie(w, &http.Cookie{Name: CookieName, Value: "", Path: "/", HttpOnly: true, Secure: s.Secure,
		SameSite: http.SameSiteLaxMode, MaxAge: -1})
}

// FromRequest returns the raw session id in the request's cookie, or "".
func FromRequest(r *http.Request) string {
	if c, err := r.Cookie(CookieName); err == nil {
		return c.Value
	}
	return ""
}
