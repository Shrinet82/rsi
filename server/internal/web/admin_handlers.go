package web

import (
	"errors"
	"net/http"
	"strconv"

	"github.com/go-chi/chi/v5"

	"github.com/Shrinet82/rsi/server/internal/tickets"
)

type areasData struct {
	Areas   []tickets.Area
	Users   []tickets.User
	EditID  int64 // the row whose rejected edit is shown
	Created bool
}

func (s *Server) areaList(w http.ResponseWriter, r *http.Request) {
	s.showAreas(w, r, http.StatusOK, page{Notice: map[string]string{"1": "Area saved."}[r.URL.Query().Get("saved")]}, 0)
}

func (s *Server) showAreas(w http.ResponseWriter, r *http.Request, status int, p page, editID int64) {
	areas, err := s.tickets.Areas(r.Context(), true)
	if err != nil {
		s.fail(w, "areas", err)
		return
	}
	users, err := s.tickets.Users(r.Context())
	if err != nil {
		s.fail(w, "users", err)
		return
	}
	p.Title, p.Nav, p.Data = "Areas", "areas", areasData{Areas: areas, Users: users, EditID: editID}
	if p.Form == nil {
		p.Form = map[string]string{}
	}
	s.render(w, r, status, "areas.html", p)
}

// areaSave creates (POST /admin/areas) or updates (POST /admin/areas/{id}) an area.
func (s *Server) areaSave(w http.ResponseWriter, r *http.Request) {
	var id int64
	if raw := chi.URLParam(r, "id"); raw != "" {
		var err error
		if id, err = strconv.ParseInt(raw, 10, 64); err != nil {
			s.message(w, r, http.StatusNotFound, "Area not found", "There is no area at this address.")
			return
		}
	}
	_, err := s.tickets.SaveArea(r.Context(), id, r.PostFormValue("name"), r.PostFormValue("description"),
		optID(r.PostFormValue("assignee")), r.PostFormValue("archived") == "1")
	if msg, ok := validationMsg(err); ok {
		s.showAreas(w, r, http.StatusUnprocessableEntity, page{Error: msg, Form: formOf(r, "name", "description", "assignee")}, id)
		return
	}
	if errors.Is(err, tickets.ErrNotFound) {
		s.message(w, r, http.StatusNotFound, "Area not found", "There is no area at this address.")
		return
	}
	if err != nil {
		s.fail(w, "save area", err)
		return
	}
	http.Redirect(w, r, "/admin/areas?saved=1", http.StatusSeeOther)
}
