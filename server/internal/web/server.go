// Package web serves the pages: routing, the Host check, security headers, sessions, static files and templates.
package web

import (
	"context"
	"crypto/sha256"
	"embed"
	"encoding/hex"
	"fmt"
	"html/template"
	"io/fs"
	"log/slog"
	"net/http"
	"strings"
	"time"
	"unicode"

	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/config"
	"github.com/Shrinet82/rsi/server/internal/learning"
	"github.com/Shrinet82/rsi/server/internal/store"
	"github.com/Shrinet82/rsi/server/internal/tickets"
	"github.com/Shrinet82/rsi/server/internal/users"
)

//go:embed templates/*.html
var templateFiles embed.FS

//go:embed static
var staticFiles embed.FS

// CSP is the Content Security Policy sent with every response (product_design.md section 10).
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; " +
	"frame-ancestors 'none'; base-uri 'none'"

type ctxKey struct{}

// Static file versions change whenever the file changes, so browsers never keep a stale copy after an upgrade.
var cssVersion, jsVersion = staticVersion("static/app.css"), staticVersion("static/app.js")

func staticVersion(name string) string {
	b, err := staticFiles.ReadFile(name)
	if err != nil {
		return "0"
	}
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:6])
}

// Server holds what the handlers need.
type Server struct {
	cfg      config.Config
	store    *store.Store
	log      *slog.Logger
	pages    map[string]*template.Template
	sessions *auth.Sessions
	hasher   *auth.Hasher
	throttle *auth.Throttle
	tickets  *tickets.Service
	learn    *learning.Service
	users    *users.Service
	now      func() time.Time
}

// New builds the HTTP handler; learn runs the triage and review rules.
func New(cfg config.Config, st *store.Store, log *slog.Logger, learn *learning.Service) (http.Handler, error) {
	return newServer(cfg, st, log, learn, auth.NewHasher(auth.DefaultParams), time.Now)
}

var pageNames = []string{"home.html", "login.html", "setup.html", "tickets.html", "ticket.html", "ticket_new.html", "areas.html", "message.html",
	"review.html", "learning.html", "users.html", "invite.html", "jobs.html"}

func newServer(cfg config.Config, st *store.Store, log *slog.Logger, learn *learning.Service, hasher *auth.Hasher, now func() time.Time) (http.Handler, error) {
	svc := tickets.New(st)
	svc.Now = now
	s := &Server{cfg: cfg, store: st, log: log, pages: map[string]*template.Template{}, hasher: hasher, now: now, tickets: svc, learn: learn,
		sessions: &auth.Sessions{W: st.W, R: st.R, Secure: cfg.SecureCookies(), Now: now}, throttle: auth.NewThrottle(now)}
	s.users = &users.Service{W: st.W, R: st.R, Hasher: hasher, Sessions: s.sessions, Now: now}
	funcs := s.funcs()
	for _, page := range pageNames {
		t, err := template.New(page).Funcs(funcs).ParseFS(templateFiles, "templates/layout.html", "templates/"+page)
		if err != nil {
			return nil, err
		}
		s.pages[page] = t
	}
	static, err := fs.Sub(staticFiles, "static")
	if err != nil {
		return nil, err
	}

	r := chi.NewRouter()
	r.Use(middleware.Recoverer, securityHeaders)
	r.Get("/healthz", s.healthz) // outside the Host check: container healthchecks use localhost
	r.Group(func(r chi.Router) {
		r.Use(s.hostCheck, s.loadSession)
		r.Handle("/static/*", http.StripPrefix("/static/", http.FileServerFS(static)))
		r.Get("/login", s.loginForm)
		r.Get("/setup", s.setupForm)
		r.With(s.sameOrigin).Post("/login", s.login)
		r.With(s.sameOrigin).Post("/setup", s.setup)
		r.Get("/invite", s.inviteForm)
		r.With(s.sameOrigin).Post("/invite", s.inviteAccept)
		r.Group(func(r chi.Router) {
			r.Use(s.requireSession, s.requireCSRF)
			r.Get("/", s.home)
			r.Post("/logout", s.logout)
			r.Get("/tickets", s.ticketList)
			r.Get("/tickets/new", s.ticketNewForm)
			r.Post("/tickets", s.ticketCreate)
			r.Get("/tickets/{id}", s.ticketView)
			r.Post("/tickets/{id}", s.ticketUpdate)
			r.Post("/tickets/{id}/comments", s.ticketComment)
			r.Post("/tickets/{id}/links", s.ticketLink)
			r.Post("/tickets/{id}/links/delete", s.ticketUnlink)
			r.Get("/review", s.reviewPage)
			r.Post("/review/{id}", s.reviewPost)
			r.Get("/learning", s.learningPage)
			r.Group(func(r chi.Router) {
				r.Use(s.requireAdmin)
				r.Get("/admin/areas", s.areaList)
				r.Post("/admin/areas", s.areaSave)
				r.Post("/admin/areas/{id}", s.areaSave)
				r.Post("/learning/improve", s.improveNow)
				r.Get("/admin/users", s.userList)
				r.Post("/admin/users", s.userInvite)
				r.Post("/admin/users/{id}", s.userChange)
				r.Get("/admin/jobs", s.jobsPage)
				r.Post("/admin/jobs/{id}/retry", s.jobRetry)
			})
		})
	})
	r.NotFound(func(w http.ResponseWriter, r *http.Request) {
		s.message(w, r, http.StatusNotFound, "Not found", "There is nothing at this address.")
	})
	return r, nil
}

func securityHeaders(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h := w.Header()
		h.Set("Content-Security-Policy", CSP)
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Referrer-Policy", "same-origin")
		next.ServeHTTP(w, r)
	})
}

// hostCheck rejects requests whose Host is not RSI_BASE_URL's host (DNS rebinding).
func (s *Server) hostCheck(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != s.cfg.BaseURL.Host {
			http.Error(w, "unexpected host", http.StatusMisdirectedRequest)
			return
		}
		next.ServeHTTP(w, r)
	})
}

// loadSession puts the request's live session, if any, in the context.
func (s *Server) loadSession(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sess, ok, err := s.sessions.Lookup(r.Context(), auth.FromRequest(r))
		if err != nil {
			s.fail(w, "session lookup", err)
			return
		}
		if ok {
			r = r.WithContext(context.WithValue(r.Context(), ctxKey{}, sess))
		}
		next.ServeHTTP(w, r)
	})
}

func sessionOf(r *http.Request) (auth.Session, bool) {
	sess, ok := r.Context().Value(ctxKey{}).(auth.Session)
	return sess, ok
}

func (s *Server) requireSession(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, ok := sessionOf(r); !ok {
			http.Redirect(w, r, "/login", http.StatusSeeOther)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func (s *Server) requireAdmin(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if sess, _ := sessionOf(r); sess.Role != "admin" {
			s.message(w, r, http.StatusForbidden, "Admins only", "Ask an admin of this RSI to make this change.")
			return
		}
		next.ServeHTTP(w, r)
	})
}

// requireCSRF checks every state-changing request made with a session.
func (s *Server) requireCSRF(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sess, _ := sessionOf(r)
		if r.Method != http.MethodGet && r.Method != http.MethodHead && !auth.ValidCSRF(r, sess) {
			http.Error(w, "missing or wrong CSRF token; reload the page and try again", http.StatusForbidden)
			return
		}
		next.ServeHTTP(w, r)
	})
}

// sameOrigin guards pre-session POSTs (login CSRF).
func (s *Server) sameOrigin(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !auth.SameOrigin(r, s.cfg.BaseURL) {
			http.Error(w, "cross-origin form refused", http.StatusForbidden)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func (s *Server) healthz(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()
	if err := s.store.R.PingContext(ctx); err != nil {
		http.Error(w, "database unavailable", http.StatusServiceUnavailable)
		return
	}
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	_, _ = w.Write([]byte("ok\n"))
}

// page is the data every template gets; Session is filled in by render.
type page struct {
	Title   string
	Nav     string // the active sidebar item
	Session *auth.Session
	Error   string
	Notice  string
	Form    map[string]string
	Data    any
	Side    sideData // sidebar counts, filled in by render for signed-in pages
}

// sideData is what the sidebar shows on every signed-in page.
type sideData struct {
	Areas      []tickets.Area
	MyOpen     int
	ReviewOpen int
	Pause      string // why triage is waiting, shown as a banner
}

func (s *Server) render(w http.ResponseWriter, r *http.Request, status int, name string, p page) {
	if sess, ok := sessionOf(r); ok {
		p.Session = &sess
		areas, err := s.tickets.Areas(r.Context(), false)
		if err != nil {
			s.fail(w, "sidebar areas", err)
			return
		}
		_, mine, err := s.tickets.List(r.Context(), tickets.Filter{Assignee: "me", Me: sess.UserID, Limit: 1})
		if err != nil {
			s.fail(w, "sidebar count", err)
			return
		}
		p.Side = sideData{Areas: areas, MyOpen: mine, ReviewOpen: s.learn.OpenCount(r.Context()), Pause: s.learn.Pause(r.Context())}
	}
	var buf strings.Builder
	if err := s.pages[name].ExecuteTemplate(&buf, "layout", p); err != nil {
		s.fail(w, "render "+name, err)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_, _ = w.Write([]byte(buf.String()))
}

func (s *Server) message(w http.ResponseWriter, r *http.Request, status int, title, text string) {
	s.render(w, r, status, "message.html", page{Title: title, Data: text})
}

func (s *Server) fail(w http.ResponseWriter, what string, err error) {
	s.log.Error(what, "err", err)
	http.Error(w, "internal error", http.StatusInternalServerError)
}

func (s *Server) funcs() template.FuncMap {
	return template.FuncMap{
		"markdown":   markdown,
		"cssVersion": func() string { return cssVersion },
		"jsVersion":  func() string { return jsVersion },
		"trustText": func(tau float64) string {
			if tau > 1 {
				return "Never yet: the model decides, with your reviews as examples."
			}
			return fmt.Sprintf("When the learner is at least %.0f%% sure; otherwise the model decides.", tau*100)
		},
		"attemptLabel": func(s string) string {
			return map[string]string{"promoted": "Promoted", "rejected": "Rejected", "no_candidate": "Nothing better"}[s]
		},
		"priorityLabel": func(p string) string {
			return map[string]string{"P1": "Urgent", "P2": "High", "P3": "Low"}[p]
		},
		"statusLabel": tickets.StatusLabel,
		"statuses":    func() []string { return tickets.Statuses },
		"priorities":  func() []string { return tickets.Priorities },
		"linkChoices": func() any { return tickets.LinkChoices },
		"initials":    initials,
		"ago":         func(ts string) string { return ago(ts, s.now()) },
		"fulltime":    fulltime,
		"key":         func(id int64) string { return fmt.Sprintf("RSI-%d", id) },
		"fieldset": func(ch choices, form map[string]string, withStatus bool) fieldSet {
			return fieldSet{Choices: ch, Form: form, WithStatus: withStatus}
		},
		"plural": func(n int, one, many string) string {
			if n == 1 {
				return one
			}
			return many
		},
	}
}

// fieldSet feeds the shared status/priority/area/assignee selects.
type fieldSet struct {
	Choices    choices
	Form       map[string]string
	WithStatus bool
}

// initials of a display name: "Ana Admin" -> "AA", "ben" -> "B".
func initials(name string) string {
	var out []rune
	for _, w := range strings.Fields(name) {
		for _, c := range w {
			if unicode.IsLetter(c) || unicode.IsDigit(c) {
				out = append(out, unicode.ToUpper(c))
				break
			}
		}
		if len(out) == 2 {
			break
		}
	}
	if len(out) == 0 {
		return "?"
	}
	return string(out)
}

// ago is a short relative time: "just now", "5m", "3h", "2d", then a date.
func ago(ts string, now time.Time) string {
	t, err := time.Parse(store.TimeFormat, ts)
	if err != nil {
		return ts
	}
	d := now.Sub(t)
	switch {
	case d < time.Minute:
		return "just now"
	case d < time.Hour:
		return fmt.Sprintf("%dm ago", int(d.Minutes()))
	case d < 24*time.Hour:
		return fmt.Sprintf("%dh ago", int(d.Hours()))
	case d < 7*24*time.Hour:
		return fmt.Sprintf("%dd ago", int(d.Hours()/24))
	case t.Year() == now.Year():
		return t.Format("Jan 2")
	}
	return t.Format("Jan 2, 2006")
}

func fulltime(ts string) string {
	t, err := time.Parse(store.TimeFormat, ts)
	if err != nil {
		return ts
	}
	return t.Format("2 Jan 2006, 15:04 UTC")
}
