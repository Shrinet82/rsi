package web

import (
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"testing"

	"github.com/Shrinet82/rsi/server/internal/store"
)

var linkRe = regexp.MustCompile(`value="http://rsi\.test:8080/invite\?token=([^"]+)"`)

func TestInviteJoinDeactivate(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	page := e.post(a, "/admin/users", url.Values{"name": {"Ben Member"}, "email": {"ben@example.com"}, "role": {"member"}}).Body.String()
	m := linkRe.FindStringSubmatch(page)
	if m == nil || !strings.Contains(page, "Invited, not joined yet") {
		t.Fatalf("the invite link must be shown once:\n%s", page)
	}
	token := m[1]
	if body := e.do("GET", "/invite?token="+token, "", nil, false).Body.String(); !strings.Contains(body, "Welcome, Ben Member") {
		t.Fatal("the invite page greets the person")
	}
	if rec := e.do("POST", "/invite", "", url.Values{"token": {token}, "password": {"tangerine-orbit-74"}, "password2": {"tangerine-orbit-74"}}, false); rec.Code != http.StatusForbidden {
		t.Fatal("accepting an invite is a pre-session POST: it needs the Origin check")
	}
	rec := e.do("POST", "/invite", "", url.Values{"token": {token}, "password": {"tangerine-orbit-74"}, "password2": {"tangerine-orbit-74"}}, true)
	c := sessionCookie(rec)
	if rec.Code != http.StatusSeeOther || c == nil {
		t.Fatalf("join: %d %s", rec.Code, rec.Body.String())
	}
	ben := e.userFor(t, c.Value)
	if e.get(ben, "/admin/users").Code != http.StatusForbidden {
		t.Fatal("members cannot manage people")
	}
	if e.do("GET", "/invite?token="+token, "", nil, false).Code != http.StatusNotFound {
		t.Fatal("an invite link works once")
	}
	var id string
	e.st.R.QueryRow("SELECT id FROM users WHERE email='ben@example.com'").Scan(&id)
	e.post(a, "/admin/users/"+id, url.Values{"action": {"deactivate"}})
	if e.get(ben, "/").Code != http.StatusSeeOther {
		t.Fatal("deactivating someone ends their session")
	}
	if login(e, "ben@example.com", "tangerine-orbit-74", "").Code != http.StatusUnauthorized {
		t.Fatal("a deactivated person cannot sign in")
	}
}

func TestLastAdminAndResetLinkPages(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	var me string
	e.st.R.QueryRow("SELECT id FROM users WHERE role='admin'").Scan(&me)
	if rec := e.post(a, "/admin/users/"+me, url.Values{"action": {"role"}, "role": {"member"}}); rec.Code != http.StatusUnprocessableEntity ||
		!strings.Contains(rec.Body.String(), "at least one active admin") {
		t.Fatalf("demoting the last admin: %d", rec.Code)
	}
	page := e.post(a, "/admin/users/"+me, url.Values{"action": {"link"}}).Body.String()
	m := linkRe.FindStringSubmatch(page)
	if m == nil {
		t.Fatal("a reset link is shown")
	}
	if body := e.do("GET", "/invite?token="+m[1], "", nil, false).Body.String(); !strings.Contains(body, "Choose a new password") {
		t.Fatal("a reset link asks for a new password")
	}
	if rec := e.do("POST", "/invite", "", url.Values{"token": {m[1]}, "password": {"short"}, "password2": {"short"}}, true); rec.Code != http.StatusBadRequest {
		t.Fatalf("weak password: %d", rec.Code)
	}
}

func TestJobsPanelRetriesFailedJobs(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	if !strings.Contains(e.get(a, "/admin/jobs").Body.String(), "No failed jobs") {
		t.Fatal("empty jobs panel")
	}
	e.st.W.Exec("INSERT INTO jobs (lane, dedupe_key, payload, state, attempts, run_after, last_error, created_at) VALUES ('triage', 'triage:9:1', '{}', 'failed', 3, ?, 'config: model not enabled', ?)", store.Now(), store.Now())
	if body := e.get(a, "/admin/jobs").Body.String(); !strings.Contains(body, "model not enabled") {
		t.Fatal("failed jobs show their error")
	}
	e.post(a, "/admin/jobs/1/retry", url.Values{})
	var state string
	var attempts int
	e.st.R.QueryRow("SELECT state, attempts FROM jobs WHERE id=1").Scan(&state, &attempts)
	if state != "queued" || attempts != 0 {
		t.Fatalf("retry: %s %d", state, attempts)
	}
}
