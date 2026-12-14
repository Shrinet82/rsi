package web

import (
	"context"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/Shrinet82/rsi/server/internal/config"
	"github.com/Shrinet82/rsi/server/internal/learning"
	"github.com/Shrinet82/rsi/server/internal/store"
)

func newTestServer(t *testing.T) http.Handler {
	t.Helper()
	cfg, err := config.Load(func(k string) string {
		return map[string]string{"RSI_BASE_URL": "http://rsi.test:8080"}[k]
	})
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
	h, err := New(cfg, st, log, learning.New(st, nil, 100, log))
	if err != nil {
		t.Fatal(err)
	}
	return h
}

func get(h http.Handler, host, path string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(http.MethodGet, path, nil)
	req.Host = host
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestHostCheck(t *testing.T) {
	h := newTestServer(t)
	if rec := get(h, "rsi.test:8080", "/login"); rec.Code != http.StatusOK {
		t.Fatalf("right host: %d", rec.Code)
	}
	for _, host := range []string{"evil.test", "rsi.test", "127.0.0.1:8080"} {
		if rec := get(h, host, "/"); rec.Code != http.StatusMisdirectedRequest {
			t.Errorf("host %q: got %d, want 421", host, rec.Code)
		}
		if rec := get(h, host, "/static/app.css"); rec.Code != http.StatusMisdirectedRequest {
			t.Errorf("static on host %q: got %d, want 421", host, rec.Code)
		}
	}
	if rec := get(h, "127.0.0.1:8080", "/healthz"); rec.Code != http.StatusOK || rec.Body.String() != "ok\n" {
		t.Fatalf("/healthz must be exempt: %d %q", rec.Code, rec.Body.String())
	}
}

func TestCSPHeader(t *testing.T) {
	h := newTestServer(t)
	for _, path := range []string{"/", "/login", "/healthz", "/static/app.css"} {
		rec := get(h, "rsi.test:8080", path)
		if got := rec.Header().Get("Content-Security-Policy"); got != CSP {
			t.Errorf("%s: CSP %q", path, got)
		}
		if rec.Header().Get("X-Content-Type-Options") != "nosniff" {
			t.Errorf("%s: missing nosniff", path)
		}
	}
	if !strings.Contains(get(h, "rsi.test:8080", "/login").Body.String(), `href="/static/app.css?v=`) {
		t.Error("layout does not link the stylesheet")
	}
}
