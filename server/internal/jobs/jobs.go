// Package jobs is the durable job queue (product_design.md Draft 3 section 9): lanes, leases, fencing and retries.
// A job is claimed with a fresh lease id; every result write names that id, so a worker whose lease was reclaimed
// cannot overwrite a newer run. One server process runs the workers, so at startup every running job is stale.
package jobs

import (
	"context"
	"crypto/rand"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

// MaxAttempts is how many counted failures a job may have before it fails for good.
const MaxAttempts = 3

// ErrStale means the job's lease was taken over; the caller must drop its result.
var ErrStale = errors.New("job lease is no longer held")

// Job is a claimed job.
type Job struct {
	ID               int64
	Lane, Key        string
	Payload          []byte
	Attempts         int
	TransientRetries int
	LeaseID          string
}

// Decode reads the payload into v.
func (j Job) Decode(v any) error { return json.Unmarshal(j.Payload, v) }

// Queue works on the store's writer connection.
type Queue struct {
	W   *sql.DB
	Now func() time.Time
}

// New returns a queue on st.
func New(st *store.Store) *Queue { return &Queue{W: st.W, Now: time.Now} }

func (q *Queue) ts(d time.Duration) string { return q.Now().Add(d).UTC().Format(store.TimeFormat) }

type execer interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

// Enqueue adds a job unless one with the same key is already queued or running; it reports whether it added one.
func (q *Queue) Enqueue(ctx context.Context, db execer, lane, key string, payload any, after time.Duration) (bool, error) {
	b, err := json.Marshal(payload)
	if err != nil {
		return false, err
	}
	res, err := db.ExecContext(ctx, "INSERT INTO jobs (lane, dedupe_key, payload, state, run_after, created_at) VALUES (?, ?, ?, 'queued', ?, ?) "+
		"ON CONFLICT DO NOTHING", lane, key, string(b), q.ts(after), q.ts(0))
	if err != nil {
		return false, err
	}
	n, _ := res.RowsAffected()
	return n == 1, nil
}

// ResetRunning returns every running job to the queue. Called once at startup, when no worker can still hold a lease.
func (q *Queue) ResetRunning(ctx context.Context) (int64, error) {
	res, err := q.W.ExecContext(ctx, "UPDATE jobs SET state='queued', lease_id=NULL, lease_until=NULL WHERE state='running'")
	if err != nil {
		return 0, err
	}
	return res.RowsAffected()
}

// Reap returns running jobs whose lease has expired (their worker died) to the queue.
func (q *Queue) Reap(ctx context.Context) (int64, error) {
	res, err := q.W.ExecContext(ctx, "UPDATE jobs SET state='queued', lease_id=NULL, lease_until=NULL WHERE state='running' AND lease_until<?", q.ts(0))
	if err != nil {
		return 0, err
	}
	return res.RowsAffected()
}

// Claim takes the oldest due job of a lane with a lease of timeout plus 30 s; it returns nil when none is due.
func (q *Queue) Claim(ctx context.Context, lane string, timeout time.Duration) (*Job, error) {
	lease := newLease()
	j := Job{LeaseID: lease}
	var payload string
	err := q.W.QueryRowContext(ctx, "UPDATE jobs SET state='running', lease_id=?, lease_until=?, attempts=attempts+1 "+
		"WHERE id=(SELECT id FROM jobs WHERE lane=? AND state='queued' AND run_after<=? ORDER BY run_after, id LIMIT 1) "+
		"RETURNING id, lane, dedupe_key, payload, attempts, transient_retries",
		lease, q.ts(timeout+30*time.Second), lane, q.ts(0)).Scan(&j.ID, &j.Lane, &j.Key, &payload, &j.Attempts, &j.TransientRetries)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	j.Payload = []byte(payload)
	return &j, nil
}

// fenced runs a state change that only applies while j still holds its lease.
func (q *Queue) fenced(ctx context.Context, db execer, j *Job, set string, args ...any) error {
	res, err := db.ExecContext(ctx, "UPDATE jobs SET "+set+" WHERE id=? AND lease_id=? AND state='running'", append(args, j.ID, j.LeaseID)...)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return ErrStale
	}
	return nil
}

// Done marks j finished. Pass the transaction that wrote the job's results, so both commit or neither does.
func (q *Queue) Done(ctx context.Context, db execer, j *Job) error {
	return q.fenced(ctx, db, j, "state='done', lease_id=NULL, lease_until=NULL, last_error=NULL")
}

// Transient requeues j after a delay without spending an attempt (throttling, a restarting brain).
func (q *Queue) Transient(ctx context.Context, j *Job, after time.Duration, why string) error {
	return q.fenced(ctx, q.W, j, "state='queued', lease_id=NULL, lease_until=NULL, attempts=attempts-1, transient_retries=transient_retries+1, "+
		"run_after=?, last_error=?", q.ts(after), why)
}

// Retry counts a failed attempt: requeue with backoff, or fail for good after MaxAttempts.
func (q *Queue) Retry(ctx context.Context, j *Job, why string) error {
	if j.Attempts >= MaxAttempts {
		return q.Fail(ctx, j, why)
	}
	return q.fenced(ctx, q.W, j, "state='queued', lease_id=NULL, lease_until=NULL, run_after=?, last_error=?",
		q.ts(time.Duration(j.Attempts)*time.Minute), why)
}

// Fail ends j now (a configuration error, or out of attempts).
func (q *Queue) Fail(ctx context.Context, j *Job, why string) error {
	return q.fenced(ctx, q.W, j, "state='failed', lease_id=NULL, lease_until=NULL, last_error=?", why)
}

// Backoff is the wait before transient retry n (1-based): 30 s, 2 min, 10 min, then hourly.
func Backoff(n int, retryAfter time.Duration) time.Duration {
	steps := []time.Duration{30 * time.Second, 2 * time.Minute, 10 * time.Minute, time.Hour}
	d := steps[min(max(n, 1), len(steps))-1]
	return max(d, retryAfter)
}

func newLease() string {
	b := make([]byte, 12)
	_, _ = rand.Read(b) // crypto/rand.Read never fails on supported platforms
	return hex.EncodeToString(b)
}
