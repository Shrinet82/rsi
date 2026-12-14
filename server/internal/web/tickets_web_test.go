package web

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/store"
)

// user is a signed-in browser: its session cookie and CSRF token.
type user struct{ cookie, csrf string }

func (e env) admin(t *testing.T) user {
	t.Helper()
	c := e.setupAdmin(t)
	return e.userFor(t, c)
}

func (e env) userFor(t *testing.T, cookie string) user {
	t.Helper()
	var csrf string
	if err := e.st.R.QueryRow("SELECT csrf FROM sessions WHERE id_hash=?", auth.HashSecret(cookie)).Scan(&csrf); err != nil {
		t.Fatal(err)
	}
	return user{cookie, csrf}
}

// member creates a member account and signs it in.
func (e env) member(t *testing.T) user {
	t.Helper()
	h, _ := auth.NewHasher(auth.Params{Memory: 1024, Time: 1, Threads: 1}).Hash("tangerine-orbit-74")
	e.st.W.Exec("INSERT INTO users (email, name, password_hash, role, created_at) VALUES ('ben@example.com', 'Ben Member', ?, 'member', ?)", h, store.Now())
	c := sessionCookie(login(e, "ben@example.com", "tangerine-orbit-74", ""))
	if c == nil {
		t.Fatal("member login failed")
	}
	return e.userFor(t, c.Value)
}

func (e env) post(u user, path string, form url.Values) *httptest.ResponseRecorder {
	form.Set("csrf", u.csrf)
	return e.do("POST", path, u.cookie, form, true)
}

func (e env) get(u user, path string) *httptest.ResponseRecorder {
	return e.do("GET", path, u.cookie, nil, false)
}

func TestTicketLifecycleThroughThePages(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	if rec := e.post(a, "/admin/areas", url.Values{"name": {"billing"}, "description": {"Payments"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("add area: %d %s", rec.Code, rec.Body.String())
	}
	if body := e.get(a, "/tickets").Body.String(); !strings.Contains(body, "No open tickets yet") {
		t.Fatal("an empty list must say so and offer to create one")
	}
	rec := e.post(a, "/tickets", url.Values{"title": {"Refund failed"}, "body": {"Card **charged** twice"}, "area": {"1"}, "priority": {"P1"}})
	if rec.Code != http.StatusSeeOther || rec.Header().Get("Location") != "/tickets/1" {
		t.Fatalf("create: %d %s", rec.Code, rec.Header().Get("Location"))
	}
	page := e.get(a, "/tickets/1").Body.String()
	for _, want := range []string{"RSI-1", "Refund failed", "<strong>charged</strong>", "created this ticket", `<option value="P1" selected>`} {
		if !strings.Contains(page, want) {
			t.Errorf("ticket page lacks %q", want)
		}
	}
	if rec := e.post(a, "/tickets/1", url.Values{"version": {"1"}, "title": {"Refund failed"}, "body": {"Card **charged** twice"},
		"status": {"in_progress"}, "priority": {"P2"}, "area": {"1"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("update: %d", rec.Code)
	}
	stale := e.post(a, "/tickets/1", url.Values{"version": {"1"}, "title": {"Other"}, "status": {"open"}})
	if stale.Code != http.StatusConflict || !strings.Contains(stale.Body.String(), "changed by someone else") {
		t.Fatalf("stale edit: %d", stale.Code)
	}
	e.post(a, "/tickets", url.Values{"title": {"Checkout down"}})
	if rec := e.post(a, "/tickets/2/links", url.Values{"kind": {"blocked_by"}, "other": {"rsi-1"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("link: %d %s", rec.Code, rec.Body.String())
	}
	if rec := e.post(a, "/tickets/2/links", url.Values{"kind": {"relates"}, "other": {"banana"}}); rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("bad link target: %d", rec.Code)
	}
	if !strings.Contains(e.get(a, "/tickets/1").Body.String(), "Blocks") {
		t.Fatal("the other side of the link must show")
	}
	if rec := e.post(a, "/tickets/1/comments", url.Values{"comment": {"Reproduced on staging"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("comment: %d", rec.Code)
	}
	list := e.get(a, "/tickets?q=checkout").Body.String()
	if !strings.Contains(list, "Checkout down") || strings.Contains(list, "Refund failed") {
		t.Fatal("search must filter the list")
	}
	if body := e.get(a, "/tickets?q=zzz").Body.String(); !strings.Contains(body, "No tickets match these filters") {
		t.Fatal("no-results must differ from the empty state")
	}
	if e.get(a, "/tickets/999").Code != http.StatusNotFound || e.get(a, "/tickets/abc").Code != http.StatusNotFound {
		t.Fatal("missing tickets are 404")
	}
}

func TestTicketTextIsNeverHTML(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	body := "<script>alert(1)</script>\n\n[click](javascript:alert(1)) ![x](https://evil.example/t.png) <img src=x onerror=alert(1)>"
	e.post(a, "/tickets", url.Values{"title": {`<b onmouseover="x">T</b>`}, "body": {body}})
	page := e.get(a, "/tickets/1").Body.String()
	for _, bad := range []string{"<script>alert", `href="javascript`, "<img", `<b onmouseover`} { // escaped text in the edit box is fine
		if strings.Contains(page, bad) {
			t.Errorf("page contains %q", bad)
		}
	}
	if !strings.Contains(page, `href="https://evil.example/t.png"`) || !strings.Contains(page, "Image: x") {
		t.Error("images must become plain links")
	}
	if !strings.Contains(page, "&lt;script&gt;alert(1)&lt;/script&gt;") || !strings.Contains(page, "<p>click ") {
		t.Error("raw HTML must show as text, and an unsafe link keeps only its words")
	}
	if !strings.Contains(page, "&lt;b onmouseover") {
		t.Error("the title must be escaped text")
	}
}

func TestMembersCannotManageAreasAndPostsNeedCSRF(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	e.admin(t)
	m := e.member(t)
	if rec := e.get(m, "/admin/areas"); rec.Code != http.StatusForbidden {
		t.Fatalf("member on areas: %d", rec.Code)
	}
	if rec := e.post(m, "/admin/areas", url.Values{"name": {"x"}}); rec.Code != http.StatusForbidden {
		t.Fatalf("member adding an area: %d", rec.Code)
	}
	if strings.Contains(e.get(m, "/").Body.String(), "/admin/areas") {
		t.Fatal("members must not see the admin link")
	}
	if rec := e.do("POST", "/tickets", m.cookie, url.Values{"title": {"x"}}, true); rec.Code != http.StatusForbidden {
		t.Fatalf("create without CSRF: %d", rec.Code)
	}
	if rec := e.post(m, "/tickets", url.Values{"title": {""}}); rec.Code != http.StatusUnprocessableEntity ||
		!strings.Contains(rec.Body.String(), "Give the ticket a title") {
		t.Fatalf("empty title: %d", rec.Code)
	}
}

func TestMyWorkShowsAssignedAndUnownedTickets(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	m := e.member(t)
	var ben string
	e.st.R.QueryRow("SELECT id FROM users WHERE email='ben@example.com'").Scan(&ben)
	e.post(a, "/admin/areas", url.Values{"name": {"infra"}, "assignee": {ben}})
	e.post(a, "/tickets", url.Values{"title": {"Disk almost full"}, "area": {"1"}}) // goes to Ben by default
	e.post(a, "/tickets", url.Values{"title": {"Deploy flaky"}, "assignee": {ben}}) // assigned directly
	home := e.get(m, "/").Body.String()
	if !strings.Contains(home, "Disk almost full") || !strings.Contains(home, "Deploy flaky") || !strings.Contains(home, "Open") {
		t.Fatalf("Ben's work: %s", home)
	}
}

func TestActivityTabsSidebarAreasAndTheScript(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	e.post(a, "/admin/areas", url.Values{"name": {"billing"}})
	e.post(a, "/tickets", url.Values{"title": {"Refund failed"}, "area": {"1"}})
	e.post(a, "/tickets/1/comments", url.Values{"comment": {"Looking into it"}})
	all := e.get(a, "/tickets/1").Body.String()
	comments := e.get(a, "/tickets/1?tab=comments").Body.String()
	history := e.get(a, "/tickets/1?tab=history").Body.String()
	if !strings.Contains(all, "Looking into it") || !strings.Contains(all, "created this ticket") {
		t.Fatal("All shows comments and events")
	}
	if !strings.Contains(comments, "Looking into it") || strings.Contains(comments, "created this ticket") {
		t.Fatal("Comments shows only comments")
	}
	if strings.Contains(history, "Looking into it") || !strings.Contains(history, "created this ticket") {
		t.Fatal("History shows only events")
	}
	if !strings.Contains(all, `href="/tickets?area=1"`) || !strings.Contains(all, `data-autosubmit`) {
		t.Fatal("the sidebar lists areas and the property pills save on change")
	}
	js := e.do("GET", "/static/app.js", "", nil, false)
	if js.Code != http.StatusOK || !strings.Contains(js.Body.String(), "requestSubmit") || !strings.Contains(all, `src="/static/app.js?v=`) {
		t.Fatalf("app.js: %d", js.Code)
	}
}
