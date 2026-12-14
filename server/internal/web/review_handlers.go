package web

import (
	"errors"
	"fmt"
	"net/http"
	"strconv"
	"unicode"

	"github.com/go-chi/chi/v5"

	"github.com/Shrinet82/rsi/server/internal/learning"
)

const reviewPageSize = 30

type reviewData struct {
	Items   []learning.Item
	Total   int
	Choices choices
}

func (s *Server) reviewPage(w http.ResponseWriter, r *http.Request) {
	s.showReview(w, r, http.StatusOK, page{Notice: map[string]string{"1": "Saved. The agent learns from this."}[r.URL.Query().Get("done")]})
}

func (s *Server) showReview(w http.ResponseWriter, r *http.Request, status int, p page) {
	items, total, err := s.learn.Queue(r.Context(), reviewPageSize)
	if err != nil {
		s.fail(w, "review queue", err)
		return
	}
	ch, err := s.choices(r)
	if err != nil {
		s.fail(w, "choices", err)
		return
	}
	p.Title, p.Nav, p.Data = "Review", "review", reviewData{Items: items, Total: total, Choices: ch}
	s.render(w, r, status, "review.html", p)
}

func (s *Server) reviewPost(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(chi.URLParam(r, "id"), 10, 64)
	if err != nil {
		s.message(w, r, http.StatusNotFound, "Suggestion not found", "There is no suggestion at this address.")
		return
	}
	sess, _ := sessionOf(r)
	area, _ := strconv.ParseInt(r.PostFormValue("area"), 10, 64)
	d := learning.Decision{Action: r.PostFormValue("action"), AreaID: area, Priority: r.PostFormValue("priority"), Reason: r.PostFormValue("reason")}
	if d.Reason != "" { // the Dismiss menu's buttons carry only the reason
		d.Action = "dismiss"
	}
	err = s.learn.Review(r.Context(), sess.UserID, id, d)
	switch {
	case errors.Is(err, learning.ErrStaleReview):
		s.showReview(w, r, http.StatusConflict, page{Error: err.Error()})
	case errors.Is(err, learning.ErrNeedValues), errors.Is(err, learning.ErrNoAccept), errors.Is(err, learning.ErrBadReason):
		s.showReview(w, r, http.StatusUnprocessableEntity, page{Error: capitalize(err.Error()) + "."})
	case err != nil:
		s.fail(w, "review", err)
	default:
		back := "/review?done=1"
		if r.PostFormValue("from") == "ticket" {
			back = fmt.Sprintf("/tickets/%d?saved=1", s.ticketOfSuggestion(r, id))
		}
		http.Redirect(w, r, back, http.StatusSeeOther)
	}
}

func (s *Server) ticketOfSuggestion(r *http.Request, id int64) int64 {
	var t int64
	_ = s.store.R.QueryRowContext(r.Context(), "SELECT ticket_id FROM suggestions WHERE id=?", id).Scan(&t)
	return t
}

func capitalize(s string) string {
	r := []rune(s)
	if len(r) > 0 {
		r[0] = unicode.ToUpper(r[0])
	}
	return string(r)
}

func (s *Server) learningPage(w http.ResponseWriter, r *http.Request) {
	st, err := s.learn.Stats(r.Context())
	if err != nil {
		s.fail(w, "learning stats", err)
		return
	}
	notice := map[string]string{"queued": "An improvement attempt is queued. It runs in the background; refresh in a minute.",
		"notready": "Not enough reviews yet: the gate needs more reviews that are at least 14 days old."}[r.URL.Query().Get("improve")]
	s.render(w, r, http.StatusOK, "learning.html", page{Title: "Learning", Nav: "learning", Notice: notice, Data: st})
}

func (s *Server) improveNow(w http.ResponseWriter, r *http.Request) {
	g, err := s.learn.GateState(r.Context())
	if err != nil {
		s.fail(w, "gate state", err)
		return
	}
	if !g.Ready {
		http.Redirect(w, r, "/learning?improve=notready", http.StatusSeeOther)
		return
	}
	if err := s.learn.MaybeImprove(r.Context()); err != nil {
		s.fail(w, "improve", err)
		return
	}
	http.Redirect(w, r, "/learning?improve=queued", http.StatusSeeOther)
}
