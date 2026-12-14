package web

import (
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"testing"

	"github.com/Shrinet82/rsi/server/internal/store"
)

// suggest writes an open suggestion as the triage job would (the web tests run without a brain).
func (e env) suggest(t *testing.T, ticket, area int64, prio string, blind bool) int64 {
	t.Helper()
	var id int64
	err := e.st.W.QueryRow("INSERT INTO suggestions (ticket_id, ticket_version, text_sha256, state, needs_human, llm_area_id, llm_priority, area_id, priority, "+
		"learner_area, learner_priority, tau_area, tau_priority, corpus_version, blind, cost_usd, created_at) VALUES (?, 1, 'x', 'open', 0, ?, ?, ?, ?, 0, 0, 1.01, 1.01, 0, ?, 0, ?) RETURNING id",
		ticket, area, prio, area, prio, blind, store.Now()).Scan(&id)
	if err != nil {
		t.Fatal(err)
	}
	return id
}

func TestCreatingATicketQueuesTriageAndTheBannerExplainsNoBrain(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	e.post(a, "/tickets", url.Values{"title": {"Refund failed"}})
	var key string
	e.st.R.QueryRow("SELECT dedupe_key FROM jobs WHERE lane='triage' AND state='queued'").Scan(&key)
	if key != "triage:1:1" {
		t.Fatalf("job %q", key)
	}
	if !strings.Contains(e.get(a, "/").Body.String(), "RSI_BRAIN_TOKEN is not set") {
		t.Fatal("without a brain the pages must say why there are no suggestions")
	}
}

func TestReviewQueueAcceptSaveDismissAndStale(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	e.post(a, "/admin/areas", url.Values{"name": {"billing"}})
	e.post(a, "/admin/areas", url.Values{"name": {"frontend"}})
	for _, title := range []string{"Refund failed", "Footer colour off", "Hello team", "Invoice wrong"} {
		e.post(a, "/tickets", url.Values{"title": {title}})
	}
	s1 := e.suggest(t, 1, 1, "P1", false)
	s2 := e.suggest(t, 2, 1, "P2", false)
	s3 := e.suggest(t, 3, 2, "P3", false)
	s4 := e.suggest(t, 4, 1, "P2", true)
	page := e.get(a, "/review").Body.String()
	if !strings.Contains(page, "4 waiting") || !strings.Contains(page, "Blind review") || strings.Count(page, `value="accept"`) != 3 {
		t.Fatalf("queue page: blind items must not offer Accept\n%s", page)
	}
	if rec := e.post(a, "/review/"+itoa(s1), url.Values{"action": {"accept"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("accept: %d", rec.Code)
	}
	if rec := e.post(a, "/review/"+itoa(s1), url.Values{"action": {"accept"}}); rec.Code != http.StatusConflict {
		t.Fatalf("a second review is stale: %d", rec.Code)
	}
	if rec := e.post(a, "/review/"+itoa(s2), url.Values{"action": {"save"}, "area": {"2"}, "priority": {"P3"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("save: %d", rec.Code)
	}
	if rec := e.post(a, "/review/"+itoa(s3), url.Values{"reason": {"not_actionable"}}); rec.Code != http.StatusSeeOther {
		t.Fatalf("dismiss: %d", rec.Code)
	}
	if rec := e.post(a, "/review/"+itoa(s4), url.Values{"action": {"accept"}}); rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("blind accept must be refused: %d", rec.Code)
	}
	var n int
	e.st.R.QueryRow("SELECT count(*) FROM corrections").Scan(&n)
	if n != 2 {
		t.Fatalf("corrections %d, want 2 (dismiss writes none)", n)
	}
	t2 := e.get(a, "/tickets/2").Body.String()
	if !strings.Contains(t2, "reviewed the agent") || !strings.Contains(t2, `<option value="P3" selected>`) {
		t.Fatal("a review sets the ticket's fields and shows in its activity")
	}
}

func TestTicketPageAcceptAndEditCountsAsReview(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	e.post(a, "/admin/areas", url.Values{"name": {"billing"}})
	e.post(a, "/tickets", url.Values{"title": {"Refund failed"}})
	e.post(a, "/tickets", url.Values{"title": {"Second"}})
	s1 := e.suggest(t, 1, 1, "P2", false)
	e.suggest(t, 2, 1, "P2", false)
	if body := e.get(a, "/tickets/1").Body.String(); !strings.Contains(body, "Agent suggests") {
		t.Fatal("the ticket page shows the open suggestion")
	}
	rec := e.post(a, "/review/"+itoa(s1), url.Values{"action": {"accept"}, "from": {"ticket"}})
	if rec.Code != http.StatusSeeOther || rec.Header().Get("Location") != "/tickets/1?saved=1" {
		t.Fatalf("accept from the ticket page returns there: %d %s", rec.Code, rec.Header().Get("Location"))
	}
	// editing ticket 2's area and priority while its suggestion is open counts as the review
	e.post(a, "/tickets/2", url.Values{"version": {"1"}, "title": {"Second"}, "status": {"open"}, "area": {"1"}, "priority": {"P1"}})
	var kind string
	e.st.R.QueryRow("SELECT kind FROM corrections WHERE ticket_id=2").Scan(&kind)
	if kind != "edited" {
		t.Fatalf("edit during an open suggestion: %q", kind)
	}
}

func TestLearningPageAndImproveNow(t *testing.T) {
	e := newEnv(t, "http://rsi.test:8080")
	a := e.admin(t)
	body := e.get(a, "/learning").Body.String()
	for _, want := range []string{"0 of 100", "Never yet: the model decides", "No attempts yet"} {
		if !strings.Contains(body, want) {
			t.Errorf("learning page lacks %q", want)
		}
	}
	if rec := e.post(a, "/learning/improve", url.Values{}); rec.Header().Get("Location") != "/learning?improve=notready" {
		t.Fatalf("improve now without enough reviews: %s", rec.Header().Get("Location"))
	}
	m := e.member(t)
	if e.post(m, "/learning/improve", url.Values{}).Code != http.StatusForbidden {
		t.Fatal("only admins may trigger an attempt")
	}
}

func itoa(n int64) string { return strconv.FormatInt(n, 10) }
