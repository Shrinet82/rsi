// Package web serves the pages: routing, the Host check, security headers, sessions, static files and templates.
package web

import (
	"context"
	"embed"
	"html/template"
	"io/fs"
	"log/slog"
	"net/http"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/config"
	"github.com/Shrinet82/rsi/server/internal/store"
)

//go:embed templates/*.html
var templateFiles embed.FS

//go:embed static
var staticFiles embed.FS

// CSP is the Content Security Policy sent with every response (product_design.md section 10).
const CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; " +
	"frame-ancestors 'none'; base-uri 'none'"

type ctxKey struct{}

// Server holds what the handlers need.
type Server struct {
	cfg      config.Config
	store    *store.Store
	log      *slog.Logger
	pages    map[string]*template.Template
	sessions *auth.Sessions
	hasher   *auth.Hasher
	throttle *auth.Throttle
	now      func() time.Time
}

// New builds the HTTP handler.
func New(cfg config.Config, st *store.Store, log *slog.Logger) (http.Handler, error) {
	return newServer(cfg, st, log, auth.NewHasher(auth.DefaultParams), time.Now)
}

func newServer(cfg config.Config, st *store.Store, log *slog.Logger, hasher *auth.Hasher, now func() time.Time) (http.Handler, error) {
	s := &Server{cfg: cfg, store: st, log: log, pages: map[string]*template.Template{}, hasher: hasher, now: now,
		sessions: &auth.Sessions{W: st.W, R: st.R, Secure: cfg.SecureCookies(), Now: now}, throttle: auth.NewThrottle(now)}
	for _, page := range []string{"home.html", "login.html", "setup.html"} {
		t, err := template.ParseFS(templateFiles, "templates/layout.html", "templates/"+page)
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
		r.Group(func(r chi.Router) {
			r.Use(s.requireSession, s.requireCSRF)
			r.Get("/", s.home)
			r.Post("/logout", s.logout)
		})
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

func (s *Server) home(w http.ResponseWriter, r *http.Request) {
	s.render(w, r, http.StatusOK, "home.html", page{Title: "RSI"})
}

// page is the data every template gets; Session is filled in by render.
type page struct {
	Title   string
	Session *auth.Session
	Error   string
	Form    map[string]string
}

func (s *Server) render(w http.ResponseWriter, r *http.Request, status int, name string, p page) {
	if sess, ok := sessionOf(r); ok {
		p.Session = &sess
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	if err := s.pages[name].ExecuteTemplate(w, "layout", p); err != nil {
		s.log.Error("render", "page", name, "err", err)
	}
}

func (s *Server) fail(w http.ResponseWriter, what string, err error) {
	s.log.Error(what, "err", err)
	http.Error(w, "internal error", http.StatusInternalServerError)
}
