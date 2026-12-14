package learning

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"sync"
	"time"

	"github.com/Shrinet82/rsi/server/internal/brain"
	"github.com/Shrinet82/rsi/server/internal/jobs"
	"github.com/Shrinet82/rsi/server/internal/store"
)

const (
	triageTimeout  = 60 * time.Second
	improveTimeout = 15 * time.Minute
	triageWorkers  = 3
	idleWait       = 2 * time.Second
	pauseRetry     = 10 * time.Minute
)

// Run starts the workers and blocks until ctx ends: three triage workers, one improve worker, a reaper every minute
// and the gate check every hour.
func (s *Service) Run(ctx context.Context) {
	if n, err := s.Q.ResetRunning(ctx); err != nil {
		s.Log.Error("reset running jobs", "err", err)
	} else if n > 0 {
		s.Log.Info("requeued jobs left running by a previous process", "jobs", n)
	}
	var wg sync.WaitGroup
	lane := func(name string, timeout time.Duration, handle func(context.Context, *jobs.Job) error) {
		defer wg.Done()
		for ctx.Err() == nil {
			j, err := s.Q.Claim(ctx, name, timeout)
			if err != nil || j == nil {
				if err != nil && ctx.Err() == nil {
					s.Log.Error("claim", "lane", name, "err", err)
				}
				sleep(ctx, idleWait)
				continue
			}
			jctx, cancel := context.WithTimeout(ctx, timeout)
			if err := handle(jctx, j); err != nil && !errors.Is(err, jobs.ErrStale) {
				s.Log.Error("job", "lane", name, "key", j.Key, "err", err)
			}
			cancel()
		}
	}
	for i := 0; i < triageWorkers; i++ {
		wg.Add(1)
		go lane("triage", triageTimeout, s.triage)
	}
	wg.Add(2)
	go lane("improve", improveTimeout, s.improve)
	go func() {
		defer wg.Done()
		reap, hourly := time.NewTicker(time.Minute), time.NewTicker(time.Hour)
		defer reap.Stop()
		defer hourly.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-reap.C:
				if _, err := s.Q.Reap(ctx); err != nil && ctx.Err() == nil {
					s.Log.Error("reap", "err", err)
				}
			case <-hourly.C:
				if err := s.MaybeImprove(ctx); err != nil && ctx.Err() == nil {
					s.Log.Error("gate check", "err", err)
				}
			}
		}
	}()
	wg.Wait()
}

func sleep(ctx context.Context, d time.Duration) {
	select {
	case <-ctx.Done():
	case <-time.After(d):
	}
}

// onBrainError applies the error table of section 8 to a job.
func (s *Service) onBrainError(ctx context.Context, j *jobs.Job, err error) error {
	var be *brain.Error
	errors.As(err, &be)
	switch brain.Classify(err) {
	case brain.Transient:
		retry := 0
		if be != nil {
			retry = be.RetryAfterS
		}
		return s.Q.Transient(ctx, j, jobs.Backoff(j.TransientRetries+1, time.Duration(retry)*time.Second), err.Error())
	case brain.PauseGlobal:
		msg := "Triage is paused: the brain's model credentials do not work. Check the AWS settings in .env."
		if be != nil && be.Code == "contract_mismatch" {
			msg = "Triage is paused: the server and the brain are different versions. Update both images."
		} else if be != nil && be.Code == "unauthorized" {
			msg = "Triage is paused: RSI_BRAIN_TOKEN differs between the server and the brain."
		}
		_ = setMeta(ctx, s.W, "triage_pause", msg)
		return s.Q.Transient(ctx, j, pauseRetry, err.Error())
	case brain.Fatal:
		return s.Q.Fail(ctx, j, err.Error())
	default:
		return s.Q.Retry(ctx, j, err.Error())
	}
}

// triage asks the brain for one ticket's suggestion and stores it with its cost, in one transaction with the job.
func (s *Service) triage(ctx context.Context, j *jobs.Job) error {
	var p triagePayload
	if err := j.Decode(&p); err != nil {
		return s.Q.Fail(ctx, j, "bad payload: "+err.Error())
	}
	var title, body string
	if err := s.R.QueryRowContext(ctx, "SELECT title, body FROM tickets WHERE id=?", p.TicketID).Scan(&title, &body); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return s.Q.Done(ctx, s.W, j)
		}
		return s.Q.Retry(ctx, j, err.Error())
	}
	var reviewed, active int
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM corrections WHERE ticket_id=?", p.TicketID).Scan(&reviewed)
	if reviewed > 0 { // a person already settled it while the job waited
		return s.Q.Done(ctx, s.W, j)
	}
	if s.Brain == nil {
		return s.Q.Transient(ctx, j, pauseRetry, "brain not configured")
	}
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM areas WHERE archived=0").Scan(&active)
	if active == 0 {
		_ = setMeta(ctx, s.W, "triage_pause", "Triage is waiting: add at least one area in Settings so the agent has somewhere to route tickets.")
		return s.Q.Transient(ctx, j, pauseRetry, "no areas")
	}
	trust, err := s.ActiveTrust(ctx)
	if err != nil {
		return s.Q.Retry(ctx, j, err.Error())
	}
	var editable string // empty: the brain's default ticket prompt
	_ = s.R.QueryRowContext(ctx, "SELECT editable FROM prompt WHERE id=1").Scan(&editable)
	text := Text(title, body)
	ask := func(c brain.Corpus) (brain.Suggestion, error) {
		return s.Brain.Suggest(ctx, brain.SuggestRequest{DBID: c.DBID, CorpusVersion: c.CorpusVersion, DeadlineMS: 50000, TicketID: p.TicketID,
			Text: text, PromptEditable: editable, TauArea: trust.Area, TauPriority: trust.Priority})
	}
	c, err := s.Corpus(ctx)
	if err != nil {
		return s.Q.Retry(ctx, j, err.Error())
	}
	sug, err := ask(c)
	if brain.Classify(err) == brain.PushCorpus {
		if c, err = s.pushCorpus(ctx); err == nil {
			sug, err = ask(c)
		}
	}
	if err != nil {
		var be *brain.Error
		if errors.As(err, &be) {
			s.recordCost(ctx, p.TicketID, be.Usage)
		}
		return s.onBrainError(ctx, j, err)
	}
	_ = setMeta(ctx, s.W, "triage_pause", "")
	return s.storeSuggestion(ctx, j, p, text, c.CorpusVersion, trust, sug)
}

func (s *Service) storeSuggestion(ctx context.Context, j *jobs.Job, p triagePayload, text string, corpus int64, trust Trust, sug brain.Suggestion) error {
	var cost float64
	for _, u := range sug.Usage {
		cost += u.CostUSD
	}
	blind := 0
	if s.Rand(100) < blindPercent {
		blind = 1
	}
	var pArea, pPrio sql.NullFloat64
	if sug.Learner != nil {
		pArea = sql.NullFloat64{Float64: sug.Learner.PArea, Valid: true}
		pPrio = sql.NullFloat64{Float64: sug.Learner.PPriority, Valid: true}
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	if _, err := tx.ExecContext(ctx, "UPDATE suggestions SET state='superseded' WHERE ticket_id=? AND state='open' AND ticket_version<?", p.TicketID, p.Version); err != nil {
		return err
	}
	res, err := tx.ExecContext(ctx, "INSERT INTO suggestions (ticket_id, ticket_version, text_sha256, state, needs_human, llm_area_id, llm_priority, "+
		"area_id, priority, learner_area, learner_priority, p_area, p_priority, tau_area, tau_priority, corpus_version, blind, cost_usd, created_at) "+
		"VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
		p.TicketID, p.Version, sha(text), sug.NeedsHuman, sug.LLM.AreaID, sug.LLM.Priority, sug.Final.AreaID, sug.Final.Priority,
		sug.Final.LearnerArea, sug.Final.LearnerPriority, pArea, pPrio, trust.Area, trust.Priority, corpus, blind, cost, now)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 1 {
		if _, err := tx.ExecContext(ctx, "INSERT INTO events (ticket_id, actor_kind, kind, created_at) VALUES (?, 'agent', 'suggested', ?)", p.TicketID, now); err != nil {
			return err
		}
	}
	for _, u := range sug.Usage {
		if _, err := tx.ExecContext(ctx, "INSERT INTO model_calls (caller, ticket_id, model, input_tokens, output_tokens, cost_usd, at) VALUES ('suggest', ?, ?, ?, ?, ?, ?)",
			p.TicketID, u.Model, u.InputTokens, u.OutputTokens, u.CostUSD, now); err != nil {
			return err
		}
	}
	if err := s.Q.Done(ctx, tx, j); err != nil {
		return err // stale: the rollback drops the duplicate result
	}
	return tx.Commit()
}

func (s *Service) recordCost(ctx context.Context, ticket int64, usage []brain.Usage) {
	for _, u := range usage {
		_, _ = s.W.ExecContext(ctx, "INSERT INTO model_calls (caller, ticket_id, model, input_tokens, output_tokens, cost_usd, at) VALUES ('suggest', ?, ?, ?, ?, ?, ?)",
			ticket, u.Model, u.InputTokens, u.OutputTokens, u.CostUSD, s.ts())
	}
}

// Gate counts what section 7's trigger needs.
type Gate struct {
	Fresh, Judged, Waiting, Need int // Waiting: reviews still inside their 14-day window
	Ready                        bool
}

// GateState computes the improve trigger: fresh >= max(MinFresh, judged), and 50 more after a no-candidate attempt.
func (s *Service) GateState(ctx context.Context) (Gate, error) {
	var g Gate
	cutoff := s.Now().Add(-editWindow).UTC().Format(store.TimeFormat)
	err := s.R.QueryRowContext(ctx, "SELECT "+
		"coalesce(sum(c.first_at<=? AND c.judged_in IS NULL),0), coalesce(sum(c.first_at<=? AND c.judged_in IS NOT NULL),0), coalesce(sum(c.first_at>?),0) "+
		"FROM corrections c JOIN suggestions s ON s.id=c.suggestion_id JOIN areas a ON a.id=c.area_id "+
		"WHERE s.needs_human=0 AND s.llm_area_id IS NOT NULL AND a.archived=0", cutoff, cutoff, cutoff).Scan(&g.Fresh, &g.Judged, &g.Waiting)
	if err != nil {
		return g, err
	}
	g.Need = max(s.MinFresh, g.Judged)
	if v, _ := meta(ctx, s.R, "gate_no_candidate_fresh"); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			g.Need = max(g.Need, n+noCandidate)
		}
	}
	g.Ready = g.Fresh >= g.Need
	return g, nil
}

// MaybeImprove enqueues the single improve job when the trigger holds.
func (s *Service) MaybeImprove(ctx context.Context) error {
	g, err := s.GateState(ctx)
	if err != nil || !g.Ready || s.Brain == nil {
		return err
	}
	_, err = s.Q.Enqueue(ctx, s.W, "improve", "improve", struct{}{}, 0)
	return err
}

// improve runs one gate attempt in the brain and records it; on a pass it promotes the new thresholds.
func (s *Service) improve(ctx context.Context, j *jobs.Job) error {
	g, err := s.GateState(ctx)
	if err != nil {
		return s.Q.Retry(ctx, j, err.Error())
	}
	if !g.Ready || s.Brain == nil {
		return s.Q.Done(ctx, s.W, j)
	}
	trust, err := s.ActiveTrust(ctx)
	if err != nil {
		return s.Q.Retry(ctx, j, err.Error())
	}
	var attempts int64
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM improve_attempts").Scan(&attempts)
	c, err := s.Corpus(ctx)
	if err != nil {
		return s.Q.Retry(ctx, j, err.Error())
	}
	req := func(c brain.Corpus) (brain.ImproveResult, error) {
		return s.Brain.Improve(ctx, brain.ImproveRequest{DBID: c.DBID, CorpusVersion: c.CorpusVersion, Seed: attempts + 1, MinFresh: s.MinFresh,
			Current: brain.Tau{Area: trust.Area, Priority: trust.Priority}, Now: s.Now().UTC().Format("2006-01-02T15:04:05")})
	}
	res, err := req(c)
	if brain.Classify(err) == brain.PushCorpus {
		if c, err = s.pushCorpus(ctx); err == nil {
			res, err = req(c)
		}
	}
	if err != nil {
		return s.onBrainError(ctx, j, err)
	}
	if res.Status == "not_ready" {
		return s.Q.Done(ctx, s.W, j)
	}
	return s.recordAttempt(ctx, j, trust, g, res)
}

func (s *Service) recordAttempt(ctx context.Context, j *jobs.Job, trust Trust, g Gate, res brain.ImproveResult) error {
	cur, _ := json.Marshal(brain.Tau{Area: trust.Area, Priority: trust.Priority})
	cand, _ := json.Marshal(res.Candidate)
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	var id int64
	err = tx.QueryRowContext(ctx, "INSERT INTO improve_attempts (at, status, reason, current_json, candidate_json, rank_n, judge_n, fresh_at_start, "+
		"gain_points, p, mde_points) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", now, res.Status, res.Reason, string(cur), string(cand),
		len(res.RankIDs), len(res.JudgeIDs), g.Fresh, res.GainPoints, res.P, res.MDEPoints).Scan(&id)
	if err != nil {
		return err
	}
	switch res.Status {
	case "no_candidate": // nothing tested, nothing used up; wait for 50 more fresh reviews
		if err := setMeta(ctx, tx, "gate_no_candidate_fresh", strconv.Itoa(g.Fresh)); err != nil {
			return err
		}
	case "promoted", "rejected":
		for _, t := range res.JudgeIDs {
			if _, err := tx.ExecContext(ctx, "UPDATE corrections SET judged_in=? WHERE ticket_id=? AND judged_in IS NULL", id, t); err != nil {
				return err
			}
		}
		if res.Status == "promoted" {
			if _, err := tx.ExecContext(ctx, "INSERT INTO trust_settings (tau_area, tau_priority, since, attempt_id) VALUES (?, ?, ?, ?)",
				res.Candidate.Area, res.Candidate.Priority, now, id); err != nil {
				return err
			}
		}
		if err := setMeta(ctx, tx, "gate_no_candidate_fresh", ""); err != nil {
			return err
		}
		if err := bumpCorpus(ctx, tx); err != nil { // judged_in changed
			return err
		}
	default:
		return fmt.Errorf("unknown improve status %q", res.Status)
	}
	if err := s.Q.Done(ctx, tx, j); err != nil {
		return err
	}
	return tx.Commit()
}
