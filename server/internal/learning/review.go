package learning

import (
	"context"
	"database/sql"
	"errors"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

// Review errors the pages show.
var (
	ErrStaleReview = errors.New("this suggestion was already reviewed or replaced; the queue has been refreshed")
	ErrNeedValues  = errors.New("choose both an area and a priority")
	ErrNoAccept    = errors.New("this one needs your own answer: pick an area and a priority, then Save")
	ErrBadReason   = errors.New("pick why you are dismissing it")
)

// Item is one open suggestion with its ticket, as the Review page shows it.
type Item struct {
	SuggestionID, TicketID         int64
	Title, Body                    string
	CreatedAt                      string
	NeedsHuman, Blind              bool
	SugAreaID                      sql.NullInt64
	SugAreaName                    sql.NullString
	SugPriority                    sql.NullString
	LearnerArea, LearnerPriority   bool
	TicketAreaID                   sql.NullInt64
	TicketPriority                 sql.NullString
	PrefillArea                    int64 // 0: none
	PrefillPriority, PrefillSource string
}

const itemCols = "s.id, t.id, t.title, t.body, s.created_at, s.needs_human, s.blind, s.area_id, sa.name, s.priority, s.learner_area, s.learner_priority, " +
	"t.area_id, t.priority FROM suggestions s JOIN tickets t ON t.id=s.ticket_id LEFT JOIN areas sa ON sa.id=s.area_id"

func scanItem(sc interface{ Scan(...any) error }) (Item, error) {
	var it Item
	err := sc.Scan(&it.SuggestionID, &it.TicketID, &it.Title, &it.Body, &it.CreatedAt, &it.NeedsHuman, &it.Blind, &it.SugAreaID, &it.SugAreaName,
		&it.SugPriority, &it.LearnerArea, &it.LearnerPriority, &it.TicketAreaID, &it.TicketPriority)
	if err != nil {
		return it, err
	}
	// pre-fill: what a person set on the ticket wins; otherwise the suggestion, unless the review is blind (section 6)
	it.PrefillSource = "suggestion"
	if it.TicketAreaID.Valid || it.TicketPriority.Valid {
		it.PrefillSource = "human"
	}
	switch {
	case it.TicketAreaID.Valid:
		it.PrefillArea = it.TicketAreaID.Int64
	case !it.Blind && it.SugAreaID.Valid:
		it.PrefillArea = it.SugAreaID.Int64
	}
	switch {
	case it.TicketPriority.Valid:
		it.PrefillPriority = it.TicketPriority.String
	case !it.Blind && it.SugPriority.Valid:
		it.PrefillPriority = it.SugPriority.String
	}
	return it, nil
}

// Queue lists open suggestions, oldest first.
func (s *Service) Queue(ctx context.Context, limit int) ([]Item, int, error) {
	var total int
	if err := s.R.QueryRowContext(ctx, "SELECT count(*) FROM suggestions WHERE state='open'").Scan(&total); err != nil {
		return nil, 0, err
	}
	rows, err := s.R.QueryContext(ctx, "SELECT "+itemCols+" WHERE s.state='open' ORDER BY s.created_at, s.id LIMIT ?", limit)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	var out []Item
	for rows.Next() {
		it, err := scanItem(rows)
		if err != nil {
			return nil, 0, err
		}
		out = append(out, it)
	}
	return out, total, rows.Err()
}

// OpenFor returns the open suggestion of a ticket, if any (for the ticket page).
func (s *Service) OpenFor(ctx context.Context, ticketID int64) (*Item, error) {
	it, err := scanItem(s.R.QueryRowContext(ctx, "SELECT "+itemCols+" WHERE s.state='open' AND s.ticket_id=? ORDER BY s.id DESC LIMIT 1", ticketID))
	if errors.Is(err, sql.ErrNoRows) {
		return nil, nil
	}
	return &it, err
}

// Decision is what a reviewer submitted: Action is accept, save or dismiss.
type Decision struct {
	Action   string
	AreaID   int64
	Priority string
	Reason   string
}

// Review applies one decision (section 6). Accept and Save write a correction, set the ticket's fields (and the area's
// default assignee when the ticket has none) and bump the corpus; Dismiss only closes the suggestion.
func (s *Service) Review(ctx context.Context, actor, suggestionID int64, d Decision) error {
	it, err := scanItem(s.R.QueryRowContext(ctx, "SELECT "+itemCols+" WHERE s.id=? AND s.state='open'", suggestionID))
	if errors.Is(err, sql.ErrNoRows) {
		return ErrStaleReview
	}
	if err != nil {
		return err
	}
	switch d.Action {
	case "dismiss":
		if d.Reason != "not_actionable" && d.Reason != "unsure" {
			return ErrBadReason
		}
		res, err := s.W.ExecContext(ctx, "UPDATE suggestions SET state='dismissed', dismiss_reason=? WHERE id=? AND state='open'", d.Reason, suggestionID)
		if err != nil {
			return err
		}
		if n, _ := res.RowsAffected(); n == 0 {
			return ErrStaleReview
		}
		return nil
	case "accept":
		if it.Blind || it.NeedsHuman || it.PrefillArea == 0 || it.PrefillPriority == "" {
			return ErrNoAccept
		}
		d.AreaID, d.Priority = it.PrefillArea, it.PrefillPriority
	case "save":
	default:
		return ErrStaleReview
	}
	if !s.activeArea(ctx, d.AreaID) || (d.Priority != "P1" && d.Priority != "P2" && d.Priority != "P3") {
		return ErrNeedValues
	}
	kind := map[string]string{"accept": "accepted", "save": "edited"}[d.Action]
	return s.settle(ctx, actor, it, d.AreaID, d.Priority, kind, "suggestion_"+kind)
}

func (s *Service) activeArea(ctx context.Context, id int64) bool {
	var n int
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM areas WHERE id=? AND archived=0", id).Scan(&n)
	return n == 1
}

// settle writes the first correction for a ticket from its open suggestion, in one transaction.
func (s *Service) settle(ctx context.Context, actor int64, it Item, area int64, prio, kind, eventKind string) error {
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, "UPDATE suggestions SET state=? WHERE id=? AND state='open'", kind, it.SuggestionID)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return ErrStaleReview
	}
	touchedArea := area != it.PrefillArea
	touchedPrio := prio != it.PrefillPriority
	if _, err := tx.ExecContext(ctx, "INSERT INTO corrections (ticket_id, suggestion_id, text, area_id, priority, kind, touched_area, touched_priority, "+
		"prefill_source, blind, first_by, first_at, last_by, last_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
		it.TicketID, it.SuggestionID, Text(it.Title, it.Body), area, prio, kind, touchedArea, touchedPrio, it.PrefillSource, it.Blind,
		actor, now, actor, now); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO correction_revisions (ticket_id, revision, area_id, priority, kind, by_user, at) VALUES (?, 1, ?, ?, ?, ?, ?)",
		it.TicketID, area, prio, kind, actor, now); err != nil {
		return err
	}
	if err := applyToTicket(ctx, tx, it.TicketID, actor, area, prio, now); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO events (ticket_id, actor_id, actor_kind, kind, created_at) VALUES (?, ?, 'user', ?, ?)",
		it.TicketID, actor, eventKind, now); err != nil {
		return err
	}
	if err := bumpCorpus(ctx, tx); err != nil {
		return err
	}
	if err := tx.Commit(); err != nil {
		return err
	}
	return s.MaybeImprove(ctx)
}

// applyToTicket sets area and priority (and the area's default assignee when none is set), logging each change.
func applyToTicket(ctx context.Context, tx *sql.Tx, ticket, actor, area int64, prio, now string) error {
	var oldArea, oldAssignee sql.NullInt64
	var oldPrio sql.NullString
	if err := tx.QueryRowContext(ctx, "SELECT area_id, priority, assignee_id FROM tickets WHERE id=?", ticket).Scan(&oldArea, &oldPrio, &oldAssignee); err != nil {
		return err
	}
	if oldArea.Valid && oldArea.Int64 == area && oldPrio.String == prio {
		return nil
	}
	if _, err := tx.ExecContext(ctx, "UPDATE tickets SET area_id=?, priority=?, assignee_id=coalesce(assignee_id, (SELECT default_assignee_id FROM areas WHERE id=?)), "+
		"version=version+1, updated_at=? WHERE id=?", area, prio, area, now, ticket); err != nil {
		return err
	}
	log := func(field, old, nw string) error {
		if old == nw {
			return nil
		}
		_, err := tx.ExecContext(ctx, "INSERT INTO events (ticket_id, actor_id, actor_kind, kind, field, old, new, created_at) VALUES (?, ?, 'user', 'field_changed', ?, ?, ?, ?)",
			ticket, actor, field, nullable(old), nullable(nw), now)
		return err
	}
	if err := log("area", idText(oldArea), idText(sql.NullInt64{Int64: area, Valid: true})); err != nil {
		return err
	}
	return log("priority", oldPrio.String, prio)
}

// TicketEdited applies section 6's rules after a person edits a ticket on its page:
//   - with an open suggestion, setting both area and priority counts as Save (an edited review);
//   - after a review, changes within 14 days of the first review update it (with a revision), later ones do not;
//   - a title or body change before any review asks for a fresh suggestion.
func (s *Service) TicketEdited(ctx context.Context, actor, ticket, newVersion int64, area sql.NullInt64, prio sql.NullString,
	fieldsChanged, textChanged bool) error {
	if fieldsChanged && area.Valid && prio.Valid {
		if it, err := s.OpenFor(ctx, ticket); err != nil {
			return err
		} else if it != nil {
			if err := s.settle(ctx, actor, *it, area.Int64, prio.String, "edited", "suggestion_edited"); err != nil && !errors.Is(err, ErrStaleReview) {
				return err
			}
			return nil
		}
		if err := s.revise(ctx, actor, ticket, area.Int64, prio.String); err != nil {
			return err
		}
	}
	if textChanged {
		return s.EnqueueTriage(ctx, ticket, newVersion)
	}
	return nil
}

// revise updates a correction within its 14-day window, keeping the first reviewer and time, and logs a revision.
func (s *Service) revise(ctx context.Context, actor, ticket, area int64, prio string) error {
	var firstAt string
	var curArea int64
	var curPrio string
	var rev int
	err := s.R.QueryRowContext(ctx, "SELECT first_at, area_id, priority, revision FROM corrections WHERE ticket_id=?", ticket).Scan(&firstAt, &curArea, &curPrio, &rev)
	if errors.Is(err, sql.ErrNoRows) {
		return nil // never reviewed (or dismissed): edits change the ticket only
	}
	if err != nil {
		return err
	}
	first, err := time.Parse(store.TimeFormat, firstAt)
	if err != nil || s.Now().Sub(first) > editWindow || (curArea == area && curPrio == prio) || !s.activeArea(ctx, area) {
		return err
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, "UPDATE corrections SET area_id=?, priority=?, kind='edited', last_by=?, last_at=?, revision=revision+1 "+
		"WHERE ticket_id=? AND revision=?", area, prio, actor, now, ticket, rev)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return nil // a concurrent revision won; the next edit will apply
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO correction_revisions (ticket_id, revision, area_id, priority, kind, by_user, at) VALUES (?, ?, ?, ?, 'edited', ?, ?)",
		ticket, rev+1, area, prio, actor, now); err != nil {
		return err
	}
	if err := bumpCorpus(ctx, tx); err != nil {
		return err
	}
	return tx.Commit()
}

func nullable(s string) any {
	if s == "" {
		return nil
	}
	return s
}

func idText(v sql.NullInt64) string {
	if !v.Valid {
		return ""
	}
	return itoa(v.Int64)
}
