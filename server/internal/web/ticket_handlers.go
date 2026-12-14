package web

import (
	"database/sql"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"strconv"
	"strings"

	"github.com/go-chi/chi/v5"

	"github.com/Shrinet82/rsi/server/internal/learning"
	"github.com/Shrinet82/rsi/server/internal/tickets"
)

const pageSize = 50

func optID(v string) sql.NullInt64 {
	n, err := strconv.ParseInt(strings.TrimSpace(v), 10, 64)
	return sql.NullInt64{Int64: n, Valid: err == nil && n > 0}
}

func optPriority(v string) sql.NullString {
	return sql.NullString{String: v, Valid: v != ""}
}

func fieldsFrom(r *http.Request) tickets.Fields {
	return tickets.Fields{Title: r.PostFormValue("title"), Body: r.PostFormValue("body"), Status: r.PostFormValue("status"),
		AreaID: optID(r.PostFormValue("area")), Priority: optPriority(r.PostFormValue("priority")), AssigneeID: optID(r.PostFormValue("assignee"))}
}

// formOf keeps what the person typed so a rejected form comes back filled in.
func formOf(r *http.Request, keys ...string) map[string]string {
	m := map[string]string{}
	for _, k := range keys {
		m[k] = r.PostFormValue(k)
	}
	return m
}

func validationMsg(err error) (string, bool) {
	var v *tickets.ValidationError
	if errors.As(err, &v) {
		return v.Msg, true
	}
	return "", false
}

type choices struct {
	Areas []tickets.Area
	Users []tickets.User
}

func (s *Server) choices(r *http.Request) (choices, error) {
	areas, err := s.tickets.Areas(r.Context(), false)
	if err != nil {
		return choices{}, err
	}
	users, err := s.tickets.Users(r.Context())
	return choices{areas, users}, err
}

// --- My work ---------------------------------------------------------------------------------------------------

type homeData struct {
	Work   tickets.MyWork
	Groups []string
}

func (s *Server) home(w http.ResponseWriter, r *http.Request) {
	sess, _ := sessionOf(r)
	work, err := s.tickets.Work(r.Context(), sess.UserID)
	if err != nil {
		s.fail(w, "my work", err)
		return
	}
	s.render(w, r, http.StatusOK, "home.html", page{Title: "My work", Nav: "home",
		Data: homeData{Work: work, Groups: []string{"in_progress", "blocked", "open"}}})
}

// --- list ------------------------------------------------------------------------------------------------------

type listData struct {
	Tickets   []tickets.Ticket
	Total     int
	Filter    tickets.Filter
	Choices   choices
	Filtered  bool
	PrevURL   string
	NextURL   string
	FirstShow int
	LastShow  int
}

func (s *Server) ticketList(w http.ResponseWriter, r *http.Request) {
	sess, _ := sessionOf(r)
	q := r.URL.Query()
	pageNo, _ := strconv.Atoi(q.Get("page"))
	pageNo = max(pageNo, 1)
	f := tickets.Filter{Status: q.Get("status"), Assignee: q.Get("assignee"), Priority: q.Get("priority"), Q: q.Get("q"),
		Me: sess.UserID, Limit: pageSize, Offset: (pageNo - 1) * pageSize}
	f.AreaID, _ = strconv.ParseInt(q.Get("area"), 10, 64)
	list, total, err := s.tickets.List(r.Context(), f)
	if err != nil {
		s.fail(w, "ticket list", err)
		return
	}
	ch, err := s.choices(r)
	if err != nil {
		s.fail(w, "choices", err)
		return
	}
	if f.Status == "" {
		f.Status = "active"
	}
	d := listData{Tickets: list, Total: total, Filter: f, Choices: ch,
		Filtered:  f.Status != "active" || f.AreaID > 0 || f.Assignee != "" || f.Priority != "" || strings.TrimSpace(f.Q) != "",
		FirstShow: f.Offset + 1, LastShow: f.Offset + len(list)}
	pageURL := func(n int) string {
		v := url.Values{}
		for k, vs := range q {
			v[k] = vs
		}
		v.Set("page", strconv.Itoa(n))
		return "/tickets?" + v.Encode()
	}
	if pageNo > 1 {
		d.PrevURL = pageURL(pageNo - 1)
	}
	if f.Offset+len(list) < total {
		d.NextURL = pageURL(pageNo + 1)
	}
	s.render(w, r, http.StatusOK, "tickets.html", page{Title: "Tickets", Nav: "tickets", Data: d})
}

// --- create ----------------------------------------------------------------------------------------------------

func (s *Server) ticketNewForm(w http.ResponseWriter, r *http.Request) {
	ch, err := s.choices(r)
	if err != nil {
		s.fail(w, "choices", err)
		return
	}
	s.render(w, r, http.StatusOK, "ticket_new.html", page{Title: "New ticket", Nav: "new", Data: ch, Form: map[string]string{}})
}

func (s *Server) ticketCreate(w http.ResponseWriter, r *http.Request) {
	sess, _ := sessionOf(r)
	id, err := s.tickets.Create(r.Context(), sess.UserID, fieldsFrom(r))
	if msg, ok := validationMsg(err); ok {
		ch, cerr := s.choices(r)
		if cerr != nil {
			s.fail(w, "choices", cerr)
			return
		}
		s.render(w, r, http.StatusUnprocessableEntity, "ticket_new.html", page{Title: "New ticket", Nav: "new", Error: msg, Data: ch,
			Form: formOf(r, "title", "body", "area", "priority", "assignee")})
		return
	}
	if err != nil {
		s.fail(w, "create ticket", err)
		return
	}
	if err := s.learn.EnqueueTriage(r.Context(), id, 1); err != nil {
		s.log.Error("enqueue triage", "ticket", id, "err", err) // the ticket exists; a later edit can enqueue again
	}
	http.Redirect(w, r, fmt.Sprintf("/tickets/%d", id), http.StatusSeeOther)
}

// --- view and change -------------------------------------------------------------------------------------------

type ticketData struct {
	Ticket     tickets.Ticket
	Suggestion *learning.Item // the open suggestion, if any
	Tab        string         // all, comments or history
	Comments   int
	Timeline   []tickets.Entry
	Links      []tickets.Link
	Choices    choices
	Saved      bool
	Conflict   bool
}

func (s *Server) ticketID(w http.ResponseWriter, r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(chi.URLParam(r, "id"), 10, 64)
	if err != nil || id <= 0 {
		s.message(w, r, http.StatusNotFound, "Ticket not found", "There is no ticket at this address.")
		return 0, false
	}
	return id, true
}

// showTicket renders the ticket page; form, when set, overrides the stored fields in the properties panel.
func (s *Server) showTicket(w http.ResponseWriter, r *http.Request, id int64, status int, p page) {
	t, err := s.tickets.Get(r.Context(), id)
	if errors.Is(err, tickets.ErrNotFound) {
		s.message(w, r, http.StatusNotFound, "Ticket not found", fmt.Sprintf("RSI-%d does not exist.", id))
		return
	}
	if err != nil {
		s.fail(w, "get ticket", err)
		return
	}
	tl, err := s.tickets.Timeline(r.Context(), id)
	if err != nil {
		s.fail(w, "timeline", err)
		return
	}
	links, err := s.tickets.Links(r.Context(), id)
	if err != nil {
		s.fail(w, "links", err)
		return
	}
	ch, err := s.choices(r)
	if err != nil {
		s.fail(w, "choices", err)
		return
	}
	d, _ := p.Data.(ticketData)
	d.Tab = r.URL.Query().Get("tab")
	if d.Tab != "comments" && d.Tab != "history" {
		d.Tab = "all"
	}
	var shown []tickets.Entry
	for _, e := range tl {
		if e.Comment != "" {
			d.Comments++
		}
		if d.Tab == "all" || (d.Tab == "comments") == (e.Comment != "") {
			shown = append(shown, e)
		}
	}
	d.Ticket, d.Timeline, d.Links, d.Choices = t, shown, links, ch
	if d.Suggestion, err = s.learn.OpenFor(r.Context(), id); err != nil {
		s.fail(w, "open suggestion", err)
		return
	}
	d.Saved = r.URL.Query().Get("saved") == "1"
	p.Title, p.Nav, p.Data = t.Key()+" "+t.Title, "tickets", d
	if p.Form == nil {
		p.Form = map[string]string{"title": t.Title, "body": t.Body, "status": t.Status, "priority": t.Priority.String,
			"area": idString(t.AreaID), "assignee": idString(t.AssigneeID)}
	}
	s.render(w, r, status, "ticket.html", p)
}

func idString(v sql.NullInt64) string {
	if !v.Valid {
		return ""
	}
	return strconv.FormatInt(v.Int64, 10)
}

func (s *Server) ticketView(w http.ResponseWriter, r *http.Request) {
	if id, ok := s.ticketID(w, r); ok {
		s.showTicket(w, r, id, http.StatusOK, page{})
	}
}

func (s *Server) ticketUpdate(w http.ResponseWriter, r *http.Request) {
	id, ok := s.ticketID(w, r)
	if !ok {
		return
	}
	sess, _ := sessionOf(r)
	version, _ := strconv.ParseInt(r.PostFormValue("version"), 10, 64)
	before, _ := s.tickets.Get(r.Context(), id)
	err := s.tickets.Update(r.Context(), sess.UserID, id, version, fieldsFrom(r))
	if err == nil {
		after, gerr := s.tickets.Get(r.Context(), id)
		if gerr == nil {
			fieldsChanged := before.AreaID != after.AreaID || before.Priority != after.Priority
			textChanged := before.Title != after.Title || before.Body != after.Body
			if lerr := s.learn.TicketEdited(r.Context(), sess.UserID, id, after.Version, after.AreaID, after.Priority, fieldsChanged, textChanged); lerr != nil {
				s.log.Error("review rules after edit", "ticket", id, "err", lerr)
			}
		}
	}
	typed := formOf(r, "title", "body", "status", "area", "priority", "assignee")
	switch {
	case errors.Is(err, tickets.ErrConflict):
		s.showTicket(w, r, id, http.StatusConflict, page{Error: err.Error(), Data: ticketData{Conflict: true}})
	case errors.Is(err, tickets.ErrNotFound):
		s.message(w, r, http.StatusNotFound, "Ticket not found", fmt.Sprintf("RSI-%d does not exist.", id))
	case err != nil:
		if msg, ok := validationMsg(err); ok {
			s.showTicket(w, r, id, http.StatusUnprocessableEntity, page{Error: msg, Form: typed})
			return
		}
		s.fail(w, "update ticket", err)
	default:
		http.Redirect(w, r, fmt.Sprintf("/tickets/%d?saved=1", id), http.StatusSeeOther)
	}
}

func (s *Server) ticketComment(w http.ResponseWriter, r *http.Request) {
	id, ok := s.ticketID(w, r)
	if !ok {
		return
	}
	sess, _ := sessionOf(r)
	err := s.tickets.AddComment(r.Context(), sess.UserID, id, r.PostFormValue("comment"))
	if msg, isValidation := validationMsg(err); isValidation {
		s.showTicket(w, r, id, http.StatusUnprocessableEntity, page{Error: msg})
		return
	}
	if errors.Is(err, tickets.ErrNotFound) {
		s.message(w, r, http.StatusNotFound, "Ticket not found", fmt.Sprintf("RSI-%d does not exist.", id))
		return
	}
	if err != nil {
		s.fail(w, "comment", err)
		return
	}
	http.Redirect(w, r, fmt.Sprintf("/tickets/%d#comment-form", id), http.StatusSeeOther)
}

func (s *Server) ticketLink(w http.ResponseWriter, r *http.Request) {
	id, ok := s.ticketID(w, r)
	if !ok {
		return
	}
	sess, _ := sessionOf(r)
	other, perr := strconv.ParseInt(strings.TrimPrefix(strings.ToUpper(strings.TrimSpace(r.PostFormValue("other"))), "RSI-"), 10, 64)
	var err error
	if perr != nil || other <= 0 {
		err = &tickets.ValidationError{Field: "link", Msg: "Enter a ticket number, like RSI-12."}
	} else {
		err = s.tickets.AddLink(r.Context(), sess.UserID, id, other, r.PostFormValue("kind"))
	}
	if msg, isValidation := validationMsg(err); isValidation {
		s.showTicket(w, r, id, http.StatusUnprocessableEntity, page{Error: msg})
		return
	}
	if err != nil {
		s.fail(w, "link", err)
		return
	}
	http.Redirect(w, r, fmt.Sprintf("/tickets/%d#links", id), http.StatusSeeOther)
}

func (s *Server) ticketUnlink(w http.ResponseWriter, r *http.Request) {
	id, ok := s.ticketID(w, r)
	if !ok {
		return
	}
	sess, _ := sessionOf(r)
	from, _ := strconv.ParseInt(r.PostFormValue("from"), 10, 64)
	to, _ := strconv.ParseInt(r.PostFormValue("to"), 10, 64)
	err := s.tickets.RemoveLink(r.Context(), sess.UserID, id, from, to, r.PostFormValue("kind"))
	if err != nil && !errors.Is(err, tickets.ErrNotFound) { // already removed: the page simply shows the current links
		s.fail(w, "unlink", err)
		return
	}
	http.Redirect(w, r, fmt.Sprintf("/tickets/%d#links", id), http.StatusSeeOther)
}
