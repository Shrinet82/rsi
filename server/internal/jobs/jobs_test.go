package jobs

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

var ctx = context.Background()

func queue(t *testing.T) (*Queue, *time.Time) {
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
	q := New(st)
	q.Now = func() time.Time { return clock }
	return q, &clock
}

func state(t *testing.T, q *Queue, id int64) (s string, attempts, transient int) {
	t.Helper()
	q.W.QueryRow("SELECT state, attempts, transient_retries FROM jobs WHERE id=?", id).Scan(&s, &attempts, &transient)
	return
}

func TestEnqueueIsSingleFlightPerKeyButAllowsALaterRun(t *testing.T) {
	q, _ := queue(t)
	if ok, _ := q.Enqueue(ctx, q.W, "improve", "improve", map[string]int{}, 0); !ok {
		t.Fatal("first enqueue")
	}
	if ok, _ := q.Enqueue(ctx, q.W, "improve", "improve", map[string]int{}, 0); ok {
		t.Fatal("a second live job with the same key must be refused")
	}
	j, _ := q.Claim(ctx, "improve", time.Minute)
	if ok, _ := q.Enqueue(ctx, q.W, "improve", "improve", nil, 0); ok {
		t.Fatal("still refused while the first one runs")
	}
	if err := q.Done(ctx, q.W, j); err != nil {
		t.Fatal(err)
	}
	if ok, _ := q.Enqueue(ctx, q.W, "improve", "improve", nil, 0); !ok {
		t.Fatal("after it finished, a new one is allowed (review r2 B3)")
	}
}

func TestClaimTakesTheOldestDueJobOfItsLaneOnly(t *testing.T) {
	q, clock := queue(t)
	q.Enqueue(ctx, q.W, "triage", "triage:1:1", map[string]int{"ticket": 1}, 0)
	q.Enqueue(ctx, q.W, "triage", "triage:2:1", map[string]int{"ticket": 2}, time.Hour) // not due yet
	q.Enqueue(ctx, q.W, "improve", "improve", nil, 0)
	j, _ := q.Claim(ctx, "triage", time.Minute)
	var p struct{ Ticket int }
	if j == nil || j.Key != "triage:1:1" || j.Attempts != 1 || j.Decode(&p) != nil || p.Ticket != 1 {
		t.Fatalf("claimed %+v", j)
	}
	if next, _ := q.Claim(ctx, "triage", time.Minute); next != nil {
		t.Fatal("the other triage job is not due yet")
	}
	*clock = clock.Add(2 * time.Hour)
	if next, _ := q.Claim(ctx, "triage", time.Minute); next == nil || next.Key != "triage:2:1" {
		t.Fatal("due later means claimable later")
	}
}

func TestAStaleWorkerCannotWriteAfterItsLeaseWasReclaimed(t *testing.T) {
	q, clock := queue(t)
	q.Enqueue(ctx, q.W, "triage", "k", nil, 0)
	old, _ := q.Claim(ctx, "triage", time.Minute)
	*clock = clock.Add(2 * time.Minute) // past timeout + 30 s
	if n, _ := q.Reap(ctx); n != 1 {
		t.Fatal("the expired lease must be reaped")
	}
	fresh, _ := q.Claim(ctx, "triage", time.Minute)
	if err := q.Done(ctx, q.W, old); !errors.Is(err, ErrStale) {
		t.Fatalf("the stale worker's result must be refused: %v", err)
	}
	if err := q.Done(ctx, q.W, fresh); err != nil {
		t.Fatal(err)
	}
	if s, attempts, _ := state(t, q, fresh.ID); s != "done" || attempts != 2 {
		t.Fatalf("state %s attempts %d", s, attempts)
	}
}

func TestTransientRetriesDoNotSpendAttemptsAndCountedOnesFailAfterThree(t *testing.T) {
	q, clock := queue(t)
	q.Enqueue(ctx, q.W, "triage", "k", nil, 0)
	for i := 0; i < 5; i++ {
		j, _ := q.Claim(ctx, "triage", time.Minute)
		if j == nil {
			t.Fatalf("round %d: nothing to claim", i)
		}
		q.Transient(ctx, j, time.Second, "throttled")
		*clock = clock.Add(2 * time.Second)
	}
	if s, attempts, transient := state(t, q, 1); s != "queued" || attempts != 0 || transient != 5 {
		t.Fatalf("after 5 throttles: %s attempts=%d transient=%d", s, attempts, transient)
	}
	for i := 0; i < MaxAttempts; i++ {
		*clock = clock.Add(time.Hour)
		j, _ := q.Claim(ctx, "triage", time.Minute)
		q.Retry(ctx, j, "boom")
	}
	if s, attempts, _ := state(t, q, 1); s != "failed" || attempts != MaxAttempts {
		t.Fatalf("after %d counted failures: %s attempts=%d", MaxAttempts, s, attempts)
	}
}

func TestResetRunningAtStartupAndBackoff(t *testing.T) {
	q, _ := queue(t)
	q.Enqueue(ctx, q.W, "triage", "k", nil, 0)
	q.Claim(ctx, "triage", time.Minute)
	if n, _ := q.ResetRunning(ctx); n != 1 {
		t.Fatal("a running job at startup belongs to a dead process")
	}
	if j, _ := q.Claim(ctx, "triage", time.Minute); j == nil {
		t.Fatal("it must be claimable again")
	}
	for n, want := range map[int]time.Duration{1: 30 * time.Second, 2: 2 * time.Minute, 4: time.Hour, 9: time.Hour} {
		if got := Backoff(n, 0); got != want {
			t.Errorf("Backoff(%d) = %v, want %v", n, got, want)
		}
	}
	if Backoff(1, 5*time.Minute) != 5*time.Minute {
		t.Error("a longer retry-after from the brain wins")
	}
}
