package web

import (
	"context"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/config"
	"github.com/Shrinet82/rsi/server/internal/learning"
	"github.com/Shrinet82/rsi/server/internal/store"
)

type env struct {
	h    http.Handler
	st   *store.Store
	base string
}

func newEnv(t *testing.T, baseURL string) env {
	t.Helper()
	cfg, err := config.Load(func(k string) string { return map[string]string{"RSI_BASE_URL": baseURL}[k] })
	if err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(context.Background(), t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	if _, err := st.Migrate(context.Background()); err != nil {
		t.Fatal(err)
	}
	log := slog.New(slog.NewTextHandler(io.Discard, nil))
	h, err := newServer(cfg, st, log, learning.New(st, nil, 100, log),
		auth.NewHasher(auth.Params{Memory: 1024, Time: 1, Threads: 1}), time.Now)
	if err != nil {
		t.Fatal(err)
	}
	return env{h, st, baseURL}
}

// do sends a request as a browser on the right host would, with the given cookie and form.
func (e env) do(method, path, cookie string, form url.Values, origin bool) *httptest.ResponseRecorder {
	var body io.Reader
	if form != nil {
		body = strings.NewReader(form.Encode())
	}
	req := httptest.NewRequest(method, path, body)
	u, _ := url.Parse(e.base)
	req.Host = u.Host
	if form != nil {
		req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	}
	if origin {
		req.Header.Set("Origin", e.base)
	}
	if cookie != "" {
		req.AddCookie(&http.Cookie{Name: auth.CookieName, Value: cookie})
	}
	rec := httptest.NewRecorder()
	e.h.ServeHTTP(rec, req)
	return rec
}

func sessionCookie(rec *httptest.ResponseRecorder) *http.Cookie {
	for _, c := range rec.Result().Cookies() {
		if c.Name == auth.CookieName {
			return c
		}
	}
	return nil
}

// setupAdmin runs the real setup flow and returns the admin's session cookie value.
func (e env) setupAdmin(t *testing.T) string {
	t.Helper()
	link, err := SetupLink(context.Background(), e.st, e.base, time.Now())
	if err != nil || link == "" {
		t.Fatalf("setup link %q err %v", link, err)
	}
	token := strings.SplitN(link, "token=", 2)[1]
	if rec := e.do("GET", "/setup?token="+token, "", nil, false); rec.Code != http.StatusOK {
		t.Fatalf("setup form: %d", rec.Code)
	}
	rec := e.do("POST", "/setup", "", url.Values{"token": {token}, "name": {"Ana Admin"}, "email": {"Ana@Example.com"},
		"password": {"tangerine-orbit-74"}, "password2": {"tangerine-orbit-74"}}, true)
	c := sessionCookie(rec)
	if rec.Code != http.StatusSeeOther || c == nil {
		t.Fatalf("setup: %d %s", rec.Code, rec.Body.String())
	}
	if again := e.do("POST", "/setup", "", url.Values{"token": {token}, "name": {"Eve"}, "email": {"eve@x.test"},
		"password": {"tangerine-orbit-74"}, "password2": {"tangerine-orbit-74"}}, true); again.Code != http.StatusNotFound {
		t.Fatalf("a used setup link must fail: %d", again.Code)
	}
	if link, _ := SetupLink(context.Background(), e.st, e.base, time.Now()); link != "" {
		t.Fatal("no setup link once an admin exists")
	}
	return c.Value
}

func login(e env, email, password, cookie string) *httptest.ResponseRecorder {
	return e.do("POST", "/login", cookie, url.Values{"email": {email}, "password": {password}}, true)
}

func TestSetupThenHomeShowsTheAdmin(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	if rec := e.do("GET", "/", "", nil, false); rec.Code != http.StatusSeeOther || rec.Header().Get("Location") != "/login" {
		t.Fatalf("anonymous home: %d %s", rec.Code, rec.Header().Get("Location"))
	}
	if body := e.do("GET", "/login", "", nil, false).Body.String(); !strings.Contains(body, "not set up yet") {
		t.Fatal("login page must explain the missing setup")
	}
	cookie := e.setupAdmin(t)
	body := e.do("GET", "/", cookie, nil, false).Body.String()
	if !strings.Contains(body, ">Ana Admin</span>") || !strings.Contains(body, "Nothing is assigned to you") || !strings.Contains(body, "/admin/areas") {
		t.Fatalf("home: %s", body)
	}
}

func TestSetupRejectsWeakInput(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	link, _ := SetupLink(context.Background(), e.st, e.base, time.Now())
	token := strings.SplitN(link, "token=", 2)[1]
	for _, c := range []struct{ field, value, want string }{
		{"password", "short-pass1", "at least 12"},
		{"password", "password1234", "too common"},
		{"email", "not-an-email", "valid email"},
		{"password2", "something-else-99", "differ"},
	} {
		f := url.Values{"token": {token}, "name": {"Ana"}, "email": {"ana@x.test"}, "password": {"tangerine-orbit-74"}, "password2": {"tangerine-orbit-74"}}
		f.Set(c.field, c.value)
		if c.field == "password" {
			f.Set("password2", c.value)
		}
		rec := e.do("POST", "/setup", "", f, true)
		if rec.Code != http.StatusBadRequest || !strings.Contains(rec.Body.String(), c.want) {
			t.Errorf("%s=%q: %d, body lacks %q", c.field, c.value, rec.Code, c.want)
		}
	}
	if !auth.TokenUsable(context.Background(), e.st.R, token, "setup", time.Now()) {
		t.Fatal("a rejected form must not use up the setup link")
	}
}

func TestLoginRotatesSession(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	first := e.setupAdmin(t)
	if rec := login(e, "ana@example.com", "wrong-password-99", ""); rec.Code != http.StatusUnauthorized || sessionCookie(rec) != nil {
		t.Fatalf("wrong password: %d", rec.Code)
	}
	if rec := login(e, "nobody@example.com", "tangerine-orbit-74", ""); rec.Code != http.StatusUnauthorized {
		t.Fatalf("unknown email: %d", rec.Code)
	}
	rec := login(e, "ANA@example.com ", "tangerine-orbit-74", first)
	second := sessionCookie(rec)
	if rec.Code != http.StatusSeeOther || second == nil || second.Value == first {
		t.Fatalf("login must issue a new session id: %d", rec.Code)
	}
	if e.do("GET", "/", first, nil, false).Code != http.StatusSeeOther {
		t.Fatal("the previous session must end at login")
	}
	if e.do("GET", "/", second.Value, nil, false).Code != http.StatusOK {
		t.Fatal("the new session must work")
	}
}

func TestLoginThrottled(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	e.setupAdmin(t)
	for i := 0; i < 5; i++ {
		login(e, "ana@example.com", "wrong-password-99", "")
	}
	rec := login(e, "ana@example.com", "tangerine-orbit-74", "")
	if rec.Code != http.StatusTooManyRequests || !strings.Contains(rec.Body.String(), "Try again in") {
		t.Fatalf("6th attempt right after 5 failures: %d", rec.Code)
	}
}

func TestCSRFRequiredOnPost(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	cookie := e.setupAdmin(t)
	if rec := e.do("POST", "/logout", cookie, url.Values{}, true); rec.Code != http.StatusForbidden {
		t.Fatalf("logout without CSRF: %d", rec.Code)
	}
	if rec := e.do("POST", "/logout", cookie, url.Values{"csrf": {"forged"}}, true); rec.Code != http.StatusForbidden {
		t.Fatalf("logout with a forged CSRF: %d", rec.Code)
	}
	if e.do("GET", "/", cookie, nil, false).Code != http.StatusOK {
		t.Fatal("a refused logout must not end the session")
	}
}

func TestLogoutDeletesSession(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	cookie := e.setupAdmin(t)
	var csrf string
	e.st.R.QueryRow("SELECT csrf FROM sessions WHERE id_hash=?", auth.HashSecret(cookie)).Scan(&csrf)
	if !strings.Contains(e.do("GET", "/", cookie, nil, false).Body.String(), `content="`+csrf+`"`) {
		t.Fatal("pages must carry the CSRF token for forms and htmx")
	}
	rec := e.do("POST", "/logout", cookie, url.Values{"csrf": {csrf}}, true)
	if rec.Code != http.StatusSeeOther || sessionCookie(rec) == nil || sessionCookie(rec).MaxAge >= 0 {
		t.Fatalf("logout: %d", rec.Code)
	}
	var n int
	e.st.R.QueryRow("SELECT count(*) FROM sessions").Scan(&n)
	if n != 0 || e.do("GET", "/", cookie, nil, false).Code != http.StatusSeeOther {
		t.Fatal("the session must be gone after logout")
	}
}

func TestOriginCheckPreSession(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	e.setupAdmin(t)
	rec := e.do("POST", "/login", "", url.Values{"email": {"ana@example.com"}, "password": {"tangerine-orbit-74"}}, false)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("login without Origin: %d", rec.Code)
	}
}

func TestSecureFlagFollowsBaseURL(t *testing.T) {
	for base, secure := range map[string]bool{"http://rsi.test:8080": false, "https://rsi.test": true} {
		e := newEnv(t, base)
		e.setupAdmin(t)
		c := sessionCookie(login(e, "ana@example.com", "tangerine-orbit-74", ""))
		if c == nil || c.Secure != secure || !c.HttpOnly || c.SameSite != http.SameSiteLaxMode {
			t.Errorf("%s: cookie %+v", base, c)
		}
	}
}
