// Package learning turns tickets into suggestions and reviews into learning data (product_design.md Draft 3,
// milestone 4): it builds the corpus the brain needs, runs the triage and improve jobs, applies the review rules of
// section 6 and decides when the gate may run (section 7).
package learning

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"errors"
	"fmt"
	"log/slog"
	"math/rand/v2"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/Shrinet82/rsi/server/internal/brain"
	"github.com/Shrinet82/rsi/server/internal/jobs"
	"github.com/Shrinet82/rsi/server/internal/store"
)

const (
	maxText      = 4000                // characters of title + body the brain sees
	editWindow   = 14 * 24 * time.Hour // corrections may change for 14 days after the first review
	blindPercent = 15                  // reviews that hide the suggestion, to measure habit bias
	noCandidate  = 50                  // fresh reviews needed after a no-candidate attempt before the next check
)

// Service holds what the jobs and pages need. Brain is nil when RSI_BRAIN_TOKEN is not set.
type Service struct {
	W, R     *sql.DB
	Q        *jobs.Queue
	Brain    *brain.Client
	Log      *slog.Logger
	Now      func() time.Time
	MinFresh int
	Rand     func(n int) int // random number in [0, n); replaceable in tests
}

func (s *Service) ts() string { return s.Now().UTC().Format(store.TimeFormat) }

// Text is what the brain reads for a ticket: title, a blank line, body, cut to 4,000 characters.
func Text(title, body string) string {
	t := strings.TrimSpace(title)
	if b := strings.TrimSpace(body); b != "" {
		t += "\n\n" + b
	}
	if utf8.RuneCountInString(t) > maxText {
		t = string([]rune(t)[:maxText])
	}
	return t
}

func sha(s string) string {
	h := sha256.Sum256([]byte(s))
	return hex.EncodeToString(h[:])
}

// triagePayload is a triage job's payload.
type triagePayload struct {
	TicketID int64 `json:"ticket_id"`
	Version  int64 `json:"version"`
}

// EnqueueTriage asks for a suggestion for this ticket version, unless the ticket already has a review.
func (s *Service) EnqueueTriage(ctx context.Context, ticketID, version int64) error {
	var reviewed int
	if err := s.R.QueryRowContext(ctx, "SELECT count(*) FROM corrections WHERE ticket_id=?", ticketID).Scan(&reviewed); err != nil {
		return err
	}
	if reviewed > 0 {
		return nil
	}
	_, err := s.Q.Enqueue(ctx, s.W, "triage", fmt.Sprintf("triage:%d:%d", ticketID, version), triagePayload{ticketID, version}, 0)
	return err
}

// meta reads one meta value.
func meta(ctx context.Context, db *sql.DB, key string) (string, error) {
	var v string
	err := db.QueryRowContext(ctx, "SELECT value FROM meta WHERE key=?", key).Scan(&v)
	if errors.Is(err, sql.ErrNoRows) {
		return "", nil
	}
	return v, err
}

func setMeta(ctx context.Context, db interface {
	ExecContext(context.Context, string, ...any) (sql.Result, error)
}, key, value string) error {
	_, err := db.ExecContext(ctx, "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value=excluded.value", key, value)
	return err
}

// bumpCorpus increments corpus_version inside tx: every write that changes the brain's label view calls it.
func bumpCorpus(ctx context.Context, tx *sql.Tx) error {
	_, err := tx.ExecContext(ctx, "UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='corpus_version'")
	return err
}

// Trust is the active pair of learner thresholds.
type Trust struct {
	Area, Priority float64
	Since          string
}

// ActiveTrust returns the newest trust_settings row.
func (s *Service) ActiveTrust(ctx context.Context) (Trust, error) {
	var t Trust
	err := s.R.QueryRowContext(ctx, "SELECT tau_area, tau_priority, since FROM trust_settings ORDER BY id DESC LIMIT 1").Scan(&t.Area, &t.Priority, &t.Since)
	return t, err
}

// Pause is why triage is waiting, if it is (no brain, credentials, contract, no areas); empty when it is running.
func (s *Service) Pause(ctx context.Context) string {
	if s.Brain == nil {
		return "Triage is off: RSI_BRAIN_TOKEN is not set, so the agent cannot suggest yet."
	}
	v, _ := meta(ctx, s.R, "triage_pause")
	return v
}

func itoa(n int64) string { return strconv.FormatInt(n, 10) }

// Attempt is one improve attempt as the Learning page lists it.
type Attempt struct {
	At, Status, Reason string
	RankN, JudgeN      int
	Gain, P, MDE       sql.NullFloat64
	Candidate          string
}

// Stats is everything the Learning page shows.
type Stats struct {
	Gate                                 Gate
	Trust                                Trust
	Reviews, Accepted, Edited, Dismissed int
	Open, Blind                          int
	Attempts                             []Attempt
	MonthCost                            float64
	MonthCalls                           int
	FailedJobs                           int
	Pause                                string
}

// Stats gathers the Learning page.
func (s *Service) Stats(ctx context.Context) (Stats, error) {
	var st Stats
	var err error
	if st.Gate, err = s.GateState(ctx); err != nil {
		return st, err
	}
	if st.Trust, err = s.ActiveTrust(ctx); err != nil {
		return st, err
	}
	month := s.Now().UTC().Format("2006-01") + "-01T00:00:00.000Z"
	q := "SELECT (SELECT count(*) FROM corrections), (SELECT count(*) FROM corrections WHERE kind='accepted'), (SELECT count(*) FROM corrections WHERE kind='edited'), " +
		"(SELECT count(*) FROM suggestions WHERE state='dismissed'), (SELECT count(*) FROM suggestions WHERE state='open'), (SELECT count(*) FROM corrections WHERE blind=1), " +
		"(SELECT coalesce(sum(cost_usd),0) FROM model_calls WHERE at>=?), (SELECT count(*) FROM model_calls WHERE at>=?), (SELECT count(*) FROM jobs WHERE state='failed')"
	if err := s.R.QueryRowContext(ctx, q, month, month).Scan(&st.Reviews, &st.Accepted, &st.Edited, &st.Dismissed, &st.Open, &st.Blind,
		&st.MonthCost, &st.MonthCalls, &st.FailedJobs); err != nil {
		return st, err
	}
	rows, err := s.R.QueryContext(ctx, "SELECT at, status, reason, rank_n, judge_n, gain_points, p, mde_points, candidate_json FROM improve_attempts ORDER BY id DESC LIMIT 20")
	if err != nil {
		return st, err
	}
	defer rows.Close()
	for rows.Next() {
		var a Attempt
		if err := rows.Scan(&a.At, &a.Status, &a.Reason, &a.RankN, &a.JudgeN, &a.Gain, &a.P, &a.MDE, &a.Candidate); err != nil {
			return st, err
		}
		st.Attempts = append(st.Attempts, a)
	}
	st.Pause = s.Pause(ctx)
	return st, rows.Err()
}

// OpenCount is the number of suggestions waiting for review (for the sidebar).
func (s *Service) OpenCount(ctx context.Context) int {
	var n int
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM suggestions WHERE state='open'").Scan(&n)
	return n
}

// New returns a Service on st. b may be nil (no brain configured).
func New(st *store.Store, b *brain.Client, minFresh int, log *slog.Logger) *Service {
	return &Service{W: st.W, R: st.R, Q: jobs.New(st), Brain: b, Log: log, Now: time.Now, MinFresh: minFresh, Rand: rand.IntN}
}

// FailedJob is a job that ran out of attempts, for the admin jobs panel.
type FailedJob struct {
	ID                   int64
	Lane, Key, LastError string
	Attempts             int
	CreatedAt            string
}

// FailedJobs lists failed jobs, newest first.
func (s *Service) FailedJobs(ctx context.Context) ([]FailedJob, error) {
	rows, err := s.R.QueryContext(ctx, "SELECT id, lane, dedupe_key, coalesce(last_error,''), attempts, created_at FROM jobs WHERE state='failed' ORDER BY id DESC LIMIT 100")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []FailedJob
	for rows.Next() {
		var j FailedJob
		if err := rows.Scan(&j.ID, &j.Lane, &j.Key, &j.LastError, &j.Attempts, &j.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, j)
	}
	return out, rows.Err()
}

// RetryJob gives a failed job a fresh set of attempts, unless the same work is already queued again.
func (s *Service) RetryJob(ctx context.Context, id int64) error {
	_, err := s.W.ExecContext(ctx, "UPDATE jobs SET state='queued', attempts=0, transient_retries=0, run_after=?, last_error=NULL "+
		"WHERE id=? AND state='failed' AND NOT EXISTS (SELECT 1 FROM jobs j2 WHERE j2.dedupe_key=jobs.dedupe_key AND j2.state IN ('queued','running'))", s.ts(), id)
	return err
}
