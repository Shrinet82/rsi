package learning

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
	"time"

	"github.com/Shrinet82/rsi/server/internal/brain"
	"github.com/Shrinet82/rsi/server/internal/jobs"
	"github.com/Shrinet82/rsi/server/internal/store"
	"github.com/Shrinet82/rsi/server/internal/tickets"
)

var ctx = context.Background()

// fakeBrain follows the contract: it needs the corpus pushed first, then answers billing/P2 with a P1 learner opinion.
type fakeBrain struct {
	mu        sync.Mutex
	corpus    *brain.Corpus
	pushes    int
	suggestFn func() (int, string) // optional override: status and body
	improve   brain.ImproveResult
}

func (f *fakeBrain) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	body, _ := io.ReadAll(r.Body)
	reply := func(code int, v any) { w.WriteHeader(code); _ = json.NewEncoder(w).Encode(v) }
	var req struct {
		DBID          string `json:"db_id"`
		CorpusVersion int64  `json:"corpus_version"`
	}
	_ = json.Unmarshal(body, &req)
	switch r.URL.Path {
	case "/v1/corpus":
		var c brain.Corpus
		_ = json.Unmarshal(body, &c)
		f.corpus, f.pushes = &c, f.pushes+1
		reply(200, map[string]any{"contract": 1, "corpus_version": c.CorpusVersion, "rows": len(c.Rows)})
		return
	}
	if f.corpus == nil || f.corpus.CorpusVersion != req.CorpusVersion || f.corpus.DBID != req.DBID {
		reply(409, map[string]any{"contract": 1, "error": "corpus_needed"})
		return
	}
	switch r.URL.Path {
	case "/v1/suggest":
		if f.suggestFn != nil {
			code, b := f.suggestFn()
			w.WriteHeader(code)
			_, _ = io.WriteString(w, b)
			return
		}
		area := f.corpus.Areas[0].ID
		reply(200, map[string]any{"contract": 1, "needs_human": false, "llm": map[string]any{"area_id": area, "priority": "P2"},
			"learner": map[string]any{"area_id": area, "p_area": 0.8, "priority": "P1", "p_priority": 0.9},
			"final":   map[string]any{"area_id": area, "priority": "P2", "learner_area": false, "learner_priority": false},
			"usage":   []map[string]any{{"model": "m", "input_tokens": 800, "output_tokens": 20, "cost_usd": 0.00005}}})
	case "/v1/improve":
		reply(200, f.improve)
	}
}

type env struct {
	svc      *Service
	tk       *tickets.Service
	fb       *fakeBrain
	clock    *time.Time
	ana, ben int64
	billing  int64
	frontend int64
}

func setup(t *testing.T) env {
	t.Helper()
	st, err := store.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	if _, err := st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	clock := time.Now()
	now := func() time.Time { return clock }
	fb := &fakeBrain{}
	srv := httptest.NewServer(fb)
	t.Cleanup(srv.Close)
	q := jobs.New(st)
	q.Now = now
	svc := &Service{W: st.W, R: st.R, Q: q, Brain: brain.New(srv.URL, "tok"), Log: slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now: now, MinFresh: 20, Rand: func(int) int { return 99 }}
	tk := tickets.New(st)
	tk.Now = now
	e := env{svc: svc, tk: tk, fb: fb, clock: &clock}
	st.W.QueryRow("INSERT INTO users (email, name, role, created_at) VALUES ('ana@x.test', 'Ana', 'admin', ?) RETURNING id", store.Now()).Scan(&e.ana)
	st.W.QueryRow("INSERT INTO users (email, name, role, created_at) VALUES ('ben@x.test', 'Ben', 'member', ?) RETURNING id", store.Now()).Scan(&e.ben)
	e.billing, _ = tk.SaveArea(ctx, 0, "billing", "payments", sql.NullInt64{Int64: e.ben, Valid: true}, false)
	e.frontend, _ = tk.SaveArea(ctx, 0, "frontend", "pages", sql.NullInt64{}, false)
	return e
}

// ticket creates a ticket and runs its triage job to completion.
func (e env) ticket(t *testing.T, title string) int64 {
	t.Helper()
	id, err := e.tk.Create(ctx, e.ana, tickets.Fields{Title: title})
	if err != nil {
		t.Fatal(err)
	}
	if err := e.svc.EnqueueTriage(ctx, id, 1); err != nil {
		t.Fatal(err)
	}
	e.runOne(t, "triage", e.svc.triage)
	return id
}

func (e env) runOne(t *testing.T, lane string, h func(context.Context, *jobs.Job) error) {
	t.Helper()
	j, err := e.svc.Q.Claim(ctx, lane, time.Minute)
	if err != nil || j == nil {
		t.Fatalf("no %s job to run (%v)", lane, err)
	}
	if err := h(ctx, j); err != nil {
		t.Fatal(err)
	}
}

func count(t *testing.T, e env, q string, args ...any) (n int) {
	t.Helper()
	if err := e.svc.R.QueryRow(q, args...).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return
}

func TestTriagePushesTheCorpusThenStoresTheSuggestionWithItsCost(t *testing.T) {
	e := setup(t)
	id := e.ticket(t, "Refund failed for card payments")
	if e.fb.pushes != 1 {
		t.Fatalf("the first suggest must trigger one corpus push, got %d", e.fb.pushes)
	}
	var state, prio string
	var area int64
	var cost float64
	e.svc.R.QueryRow("SELECT state, area_id, priority, cost_usd FROM suggestions WHERE ticket_id=?", id).Scan(&state, &area, &prio, &cost)
	if state != "open" || area != e.billing || prio != "P2" || cost != 0.00005 {
		t.Fatalf("suggestion %s %d %s %v", state, area, prio, cost)
	}
	if count(t, e, "SELECT count(*) FROM model_calls WHERE caller='suggest' AND ticket_id=?", id) != 1 ||
		count(t, e, "SELECT count(*) FROM events WHERE kind='suggested' AND actor_kind='agent'") != 1 ||
		count(t, e, "SELECT count(*) FROM jobs WHERE state='done'") != 1 {
		t.Fatal("cost, event and job state must be written with the suggestion")
	}
	if tk, _ := e.tk.Get(ctx, id); tk.AreaID.Valid || tk.Priority.Valid {
		t.Fatal("suggest-only: the ticket's fields must not change until a person reviews")
	}
}

func TestBrainErrorsFollowTheErrorTable(t *testing.T) {
	e := setup(t)
	id, _ := e.tk.Create(ctx, e.ana, tickets.Fields{Title: "x"})
	e.svc.EnqueueTriage(ctx, id, 1)
	e.fb.suggestFn = func() (int, string) { return 429, `{"contract":1,"error":"throttled","retry_after_s":90}` }
	e.runOne(t, "triage", e.svc.triage)
	var state string
	var attempts, transient int
	var runAfter string
	e.svc.R.QueryRow("SELECT state, attempts, transient_retries, run_after FROM jobs").Scan(&state, &attempts, &transient, &runAfter)
	if state != "queued" || attempts != 0 || transient != 1 {
		t.Fatalf("throttled: %s attempts=%d transient=%d", state, attempts, transient)
	}
	*e.clock = e.clock.Add(2 * time.Minute)
	e.fb.suggestFn = func() (int, string) { return 503, `{"contract":1,"error":"credentials"}` }
	e.runOne(t, "triage", e.svc.triage)
	if e.svc.Pause(ctx) == "" {
		t.Fatal("bad credentials must pause triage with a banner message")
	}
	*e.clock = e.clock.Add(11 * time.Minute)
	e.fb.suggestFn = func() (int, string) {
		return 422, `{"contract":1,"error":"config","usage":[{"model":"m","cost_usd":0.001}]}`
	}
	e.runOne(t, "triage", e.svc.triage)
	e.svc.R.QueryRow("SELECT state FROM jobs").Scan(&state)
	if state != "failed" || count(t, e, "SELECT count(*) FROM model_calls") != 1 {
		t.Fatalf("a config error fails the job and still records the spend: %s", state)
	}
}

func TestReviewRules(t *testing.T) {
	e := setup(t)
	id := e.ticket(t, "Refund failed")
	var sid int64
	e.svc.R.QueryRow("SELECT id FROM suggestions WHERE ticket_id=?", id).Scan(&sid)
	if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "dismiss", Reason: "maybe"}); !errors.Is(err, ErrBadReason) {
		t.Fatalf("dismiss needs a reason: %v", err)
	}
	if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "save", AreaID: 999, Priority: "P1"}); !errors.Is(err, ErrNeedValues) {
		t.Fatalf("save needs an active area: %v", err)
	}
	before := count(t, e, "SELECT CAST(value AS INTEGER) FROM meta WHERE key='corpus_version'")
	if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "save", AreaID: e.billing, Priority: "P1"}); err != nil {
		t.Fatal(err)
	}
	if count(t, e, "SELECT CAST(value AS INTEGER) FROM meta WHERE key='corpus_version'") != before+1 {
		t.Fatal("a review bumps the corpus version")
	}
	var kind, src string
	var touchedArea, touchedPrio bool
	e.svc.R.QueryRow("SELECT kind, touched_area, touched_priority, prefill_source FROM corrections WHERE ticket_id=?", id).Scan(&kind, &touchedArea, &touchedPrio, &src)
	if kind != "edited" || touchedArea || !touchedPrio || src != "suggestion" {
		t.Fatalf("correction %s area=%v prio=%v %s", kind, touchedArea, touchedPrio, src)
	}
	tk, _ := e.tk.Get(ctx, id)
	if tk.AreaID.Int64 != e.billing || tk.Priority.String != "P1" || tk.AssigneeName.String != "Ben" {
		t.Fatalf("the review sets the ticket's fields and the area's default assignee: %+v", tk)
	}
	if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "accept"}); !errors.Is(err, ErrStaleReview) {
		t.Fatal("a second review of the same suggestion is stale")
	}
}

func TestBlindAndNeedsHumanSuggestionsCannotBeAcceptedBlindly(t *testing.T) {
	e := setup(t)
	e.svc.Rand = func(int) int { return 0 } // every review blind
	id := e.ticket(t, "Footer colour off")
	var sid int64
	e.svc.R.QueryRow("SELECT id FROM suggestions WHERE ticket_id=?", id).Scan(&sid)
	items, _, _ := e.svc.Queue(ctx, 10)
	if len(items) != 1 || !items[0].Blind || items[0].PrefillArea != 0 || items[0].PrefillPriority != "" {
		t.Fatalf("a blind review starts empty: %+v", items)
	}
	if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "accept"}); !errors.Is(err, ErrNoAccept) {
		t.Fatalf("blind accept: %v", err)
	}
}

func TestTicketEditsDuringAndAfterReview(t *testing.T) {
	e := setup(t)
	id := e.ticket(t, "Invoice tax wrong")
	area := sql.NullInt64{Int64: e.frontend, Valid: true}
	// an edit on the ticket page while the suggestion is open counts as Save
	if err := e.svc.TicketEdited(ctx, e.ana, id, 2, area, sql.NullString{String: "P3", Valid: true}, true, false); err != nil {
		t.Fatal(err)
	}
	if count(t, e, "SELECT count(*) FROM corrections WHERE ticket_id=? AND kind='edited' AND area_id=?", id, e.frontend) != 1 ||
		count(t, e, "SELECT count(*) FROM suggestions WHERE state='edited'") != 1 {
		t.Fatal("the edit must become the review")
	}
	// within 14 days a later change revises it, keeping the first reviewer
	*e.clock = e.clock.Add(13 * 24 * time.Hour)
	e.svc.TicketEdited(ctx, e.ben, id, 3, sql.NullInt64{Int64: e.billing, Valid: true}, sql.NullString{String: "P2", Valid: true}, true, false)
	var rev int
	var firstBy, lastBy int64
	e.svc.R.QueryRow("SELECT revision, first_by, last_by FROM corrections WHERE ticket_id=?", id).Scan(&rev, &firstBy, &lastBy)
	if rev != 2 || firstBy != e.ana || lastBy != e.ben || count(t, e, "SELECT count(*) FROM correction_revisions WHERE ticket_id=?", id) != 2 {
		t.Fatalf("revision %d first %d last %d", rev, firstBy, lastBy)
	}
	// after 14 days the learning data stays as it was
	*e.clock = e.clock.Add(2 * 24 * time.Hour)
	e.svc.TicketEdited(ctx, e.ben, id, 4, area, sql.NullString{String: "P1", Valid: true}, true, true)
	e.svc.R.QueryRow("SELECT revision FROM corrections WHERE ticket_id=?", id).Scan(&rev)
	if rev != 2 || count(t, e, "SELECT count(*) FROM jobs WHERE lane='triage' AND state='queued'") != 0 {
		t.Fatal("late edits change only the ticket, and a reviewed ticket is not triaged again")
	}
}

func TestGateTriggerAndImproveRecordsAndPromotes(t *testing.T) {
	e := setup(t)
	var ids []int64
	for i := 0; i < 20; i++ {
		id := e.ticket(t, "Refund failed")
		var sid int64
		e.svc.R.QueryRow("SELECT id FROM suggestions WHERE ticket_id=?", id).Scan(&sid)
		if err := e.svc.Review(ctx, e.ben, sid, Decision{Action: "save", AreaID: e.billing, Priority: "P1"}); err != nil {
			t.Fatal(err)
		}
		ids = append(ids, id)
	}
	g, _ := e.svc.GateState(ctx)
	if g.Ready || g.Waiting != 20 || count(t, e, "SELECT count(*) FROM jobs WHERE lane='improve'") != 0 {
		t.Fatalf("reviews younger than 14 days must not trigger the gate: %+v", g)
	}
	*e.clock = e.clock.Add(15 * 24 * time.Hour)
	if g, _ = e.svc.GateState(ctx); !g.Ready || g.Fresh != 20 || g.Need != 20 {
		t.Fatalf("gate %+v", g)
	}
	e.svc.MaybeImprove(ctx)
	gain, p := 3.5, 0.01
	e.fb.improve = brain.ImproveResult{Status: "promoted", Reason: "ok", Candidate: brain.Tau{Area: 1.01, Priority: 0.7},
		RankIDs: ids[:8], JudgeIDs: ids[8:], GainPoints: &gain, P: &p}
	e.runOne(t, "improve", e.svc.improve)
	trust, _ := e.svc.ActiveTrust(ctx)
	if trust.Priority != 0.7 || count(t, e, "SELECT count(*) FROM corrections WHERE judged_in IS NOT NULL") != 12 ||
		count(t, e, "SELECT count(*) FROM improve_attempts WHERE status='promoted' AND judge_n=12") != 1 {
		t.Fatalf("promotion must record the attempt, mark judge rows and set the new trust: %+v", trust)
	}
	if g, _ = e.svc.GateState(ctx); g.Ready || g.Need != 20 || g.Judged != 12 || g.Fresh != 8 {
		t.Fatalf("after an attempt the next one needs max(min, judged) fresh rows: %+v", g)
	}
}

func TestNoCandidateNeedsFiftyMoreAndTextRules(t *testing.T) {
	e := setup(t)
	for i := 0; i < 20; i++ {
		id := e.ticket(t, "t")
		var sid int64
		e.svc.R.QueryRow("SELECT id FROM suggestions WHERE ticket_id=?", id).Scan(&sid)
		e.svc.Review(ctx, e.ben, sid, Decision{Action: "accept"})
	}
	*e.clock = e.clock.Add(15 * 24 * time.Hour)
	e.svc.MaybeImprove(ctx)
	e.fb.improve = brain.ImproveResult{Status: "no_candidate", Reason: "best is current", Candidate: brain.Tau{Area: 1.01, Priority: 1.01}}
	e.runOne(t, "improve", e.svc.improve)
	if g, _ := e.svc.GateState(ctx); g.Ready || g.Need != 70 || count(t, e, "SELECT count(*) FROM corrections WHERE judged_in IS NOT NULL") != 0 {
		t.Fatalf("no candidate: nothing judged, and 50 more fresh reviews needed: %+v", g)
	}
	if Text("  Title ", "") != "Title" || Text("T", " body ") != "T\n\nbody" {
		t.Fatal("text rule")
	}
}
