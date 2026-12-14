package web

import (
	"errors"
	"net/http"
	"strconv"

	"github.com/go-chi/chi/v5"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/users"
)

type usersData struct {
	Users []users.User
	Link  string // a just-made invite or reset link, shown once
	For   string
	Me    int64
}

func (s *Server) userList(w http.ResponseWriter, r *http.Request) {
	s.showUsers(w, r, http.StatusOK, page{}, "", "")
}

func (s *Server) showUsers(w http.ResponseWriter, r *http.Request, status int, p page, link, who string) {
	list, err := s.users.List(r.Context())
	if err != nil {
		s.fail(w, "users", err)
		return
	}
	sess, _ := sessionOf(r)
	if p.Form == nil {
		p.Form = map[string]string{}
	}
	p.Title, p.Nav, p.Data = "People", "areas", usersData{Users: list, Link: link, For: who, Me: sess.UserID}
	s.render(w, r, status, "users.html", p)
}

func (s *Server) inviteURL(raw string) string { return s.cfg.BaseURL.String() + "/invite?token=" + raw }

func (s *Server) userInvite(w http.ResponseWriter, r *http.Request) {
	email, name := r.PostFormValue("email"), r.PostFormValue("name")
	raw, err := s.users.Invite(r.Context(), email, name, r.PostFormValue("role"))
	var bad *users.Invalid
	if errors.As(err, &bad) {
		s.showUsers(w, r, http.StatusUnprocessableEntity, page{Error: bad.Msg, Form: formOf(r, "email", "name", "role")}, "", "")
		return
	}
	if err != nil {
		s.fail(w, "invite", err)
		return
	}
	s.showUsers(w, r, http.StatusOK, page{Notice: "Invited. Send this link to " + name + "; it works once, for 72 hours."}, s.inviteURL(raw), name)
}

// userChange handles role, activation and new password links for one person.
func (s *Server) userChange(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(chi.URLParam(r, "id"), 10, 64)
	if err != nil {
		s.message(w, r, http.StatusNotFound, "Not found", "There is no such person.")
		return
	}
	sess, _ := sessionOf(r)
	ctx := r.Context()
	var link string
	switch r.PostFormValue("action") {
	case "role":
		err = s.users.SetRole(ctx, id, r.PostFormValue("role"))
	case "deactivate":
		err = s.users.SetActive(ctx, sess.UserID, id, false)
	case "activate":
		err = s.users.SetActive(ctx, sess.UserID, id, true)
	case "link":
		var raw string
		if raw, err = s.users.ResetLink(ctx, id); err == nil {
			link = s.inviteURL(raw)
		}
	default:
		err = &users.Invalid{Msg: "Unknown action."}
	}
	var bad *users.Invalid
	switch {
	case errors.Is(err, users.ErrLastAdmin), errors.Is(err, users.ErrSelf), errors.Is(err, users.ErrNotFound), errors.As(err, &bad):
		s.showUsers(w, r, http.StatusUnprocessableEntity, page{Error: capitalize(err.Error()) + "."}, "", "")
	case err != nil:
		s.fail(w, "change user", err)
	case link != "":
		s.showUsers(w, r, http.StatusOK, page{Notice: "New link made. Send it to them; it works once, for 72 hours, and replaces any earlier link."}, link, "")
	case id == sess.UserID && r.PostFormValue("action") == "role":
		http.Redirect(w, r, "/login", http.StatusSeeOther) // changing your own role ends your session
	default:
		s.showUsers(w, r, http.StatusOK, page{Notice: "Saved. Their open sessions ended, so the change applies at once."}, "", "")
	}
}

// --- accepting an invite or a reset link (pre-session) --------------------------------------------------------

func (s *Server) inviteForm(w http.ResponseWriter, r *http.Request) {
	token := r.URL.Query().Get("token")
	u, kind, err := s.users.LinkUser(r.Context(), token)
	if err != nil {
		s.render(w, r, http.StatusNotFound, "invite.html", page{Title: "Link expired", Error: auth.ErrTokenInvalid.Error() + ". Ask an admin for a new one."})
		return
	}
	s.render(w, r, http.StatusOK, "invite.html", page{Title: "Choose a password", Data: map[string]string{"kind": kind, "name": u.Name, "email": u.Email},
		Form: map[string]string{"token": token}})
}

func (s *Server) inviteAccept(w http.ResponseWriter, r *http.Request) {
	token := r.PostFormValue("token")
	u, kind, lerr := s.users.LinkUser(r.Context(), token)
	retry := func(status int, msg string) {
		s.render(w, r, status, "invite.html", page{Title: "Choose a password", Error: msg,
			Data: map[string]string{"kind": kind, "name": u.Name, "email": u.Email}, Form: map[string]string{"token": token}})
	}
	if lerr != nil {
		s.render(w, r, http.StatusNotFound, "invite.html", page{Title: "Link expired", Error: auth.ErrTokenInvalid.Error() + ". Ask an admin for a new one."})
		return
	}
	if r.PostFormValue("password") != r.PostFormValue("password2") {
		retry(http.StatusBadRequest, "The two passwords differ.")
		return
	}
	id, err := s.users.SetPassword(r.Context(), token, r.PostFormValue("password"))
	var bad *users.Invalid
	switch {
	case errors.As(err, &bad):
		retry(http.StatusBadRequest, bad.Msg)
	case errors.Is(err, auth.ErrTokenInvalid):
		retry(http.StatusNotFound, err.Error())
	case err != nil:
		s.fail(w, "set password", err)
	default:
		s.startSession(w, r, id)
	}
}

// --- jobs panel --------------------------------------------------------------------------------------------------

func (s *Server) jobsPage(w http.ResponseWriter, r *http.Request) {
	failed, err := s.learn.FailedJobs(r.Context())
	if err != nil {
		s.fail(w, "failed jobs", err)
		return
	}
	notice := map[string]string{"1": "Queued again."}[r.URL.Query().Get("retried")]
	s.render(w, r, http.StatusOK, "jobs.html", page{Title: "Background jobs", Nav: "areas", Notice: notice, Data: failed})
}

func (s *Server) jobRetry(w http.ResponseWriter, r *http.Request) {
	id, _ := strconv.ParseInt(chi.URLParam(r, "id"), 10, 64)
	if err := s.learn.RetryJob(r.Context(), id); err != nil {
		s.fail(w, "retry job", err)
		return
	}
	http.Redirect(w, r, "/admin/jobs?retried=1", http.StatusSeeOther)
}
