// Package tickets holds the ticket system's data rules: tickets with optimistic versions, comments, links, areas and
// the activity log (product_design.md Draft 3, milestone 3). Handlers stay thin; every write records an events row.
package tickets

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/Shrinet82/rsi/server/internal/store"
)

// Statuses in workflow order; the first three are "active".
var Statuses = []string{"open", "in_progress", "blocked", "done", "wont_do"}

// Priorities, most urgent first.
var Priorities = []string{"P1", "P2", "P3"}

// StatusLabel is the human name of a status.
func StatusLabel(s string) string {
	return map[string]string{"open": "Open", "in_progress": "In progress", "blocked": "Blocked", "done": "Done", "wont_do": "Won't do"}[s]
}

// Active reports whether a status still needs work.
func Active(s string) bool { return s == "open" || s == "in_progress" || s == "blocked" }

const (
	maxTitle   = 200
	maxBody    = 20000
	maxComment = 10000
)

// ErrConflict means the ticket changed since the editor loaded it.
var ErrConflict = errors.New("this ticket was changed by someone else; reload to see the latest version")

// ErrNotFound means there is no such ticket, area or user.
var ErrNotFound = errors.New("not found")

// ValidationError names the field a person must fix.
type ValidationError struct{ Field, Msg string }

func (e *ValidationError) Error() string { return e.Msg }

func invalid(field, msg string) error { return &ValidationError{field, msg} }

// Ticket is one row as pages show it.
type Ticket struct {
	ID           int64
	Title, Body  string
	Status       string
	AreaID       sql.NullInt64
	AreaName     sql.NullString
	Priority     sql.NullString
	AssigneeID   sql.NullInt64
	AssigneeName sql.NullString
	ReporterID   int64
	ReporterName string
	Version      int64
	CreatedAt    string
	UpdatedAt    string
}

// Key is the id people quote, e.g. RSI-42.
func (t Ticket) Key() string { return "RSI-" + strconv.FormatInt(t.ID, 10) }

// Fields are the editable values of a ticket.
type Fields struct {
	Title, Body string
	Status      string
	AreaID      sql.NullInt64
	Priority    sql.NullString
	AssigneeID  sql.NullInt64
}

// Service runs the rules against the store. Now is replaceable in tests.
type Service struct {
	W, R *sql.DB
	Now  func() time.Time
}

// New returns a Service on st.
func New(st *store.Store) *Service { return &Service{W: st.W, R: st.R, Now: time.Now} }

func (s *Service) ts() string { return s.Now().UTC().Format(store.TimeFormat) }

// clean trims and checks the text fields and the enums.
func (s *Service) clean(ctx context.Context, f *Fields) error {
	f.Title = strings.TrimSpace(f.Title)
	f.Body = strings.TrimRight(f.Body, " \t\r\n")
	switch n := utf8.RuneCountInString(f.Title); {
	case n == 0:
		return invalid("title", "Give the ticket a title.")
	case n > maxTitle:
		return invalid("title", fmt.Sprintf("Keep the title under %d characters.", maxTitle))
	}
	if utf8.RuneCountInString(f.Body) > maxBody {
		return invalid("body", fmt.Sprintf("The description is over %d characters.", maxBody))
	}
	if f.Status == "" {
		f.Status = "open"
	}
	if !contains(Statuses, f.Status) {
		return invalid("status", "Unknown status.")
	}
	if f.Priority.Valid && !contains(Priorities, f.Priority.String) {
		return invalid("priority", "Unknown priority.")
	}
	if f.AreaID.Valid {
		var archived int
		if err := s.R.QueryRowContext(ctx, "SELECT archived FROM areas WHERE id=?", f.AreaID.Int64).Scan(&archived); err != nil || archived == 1 {
			return invalid("area", "Pick an active area.")
		}
	}
	if f.AssigneeID.Valid {
		var n int
		if err := s.R.QueryRowContext(ctx, "SELECT count(*) FROM users WHERE id=? AND active=1", f.AssigneeID.Int64).Scan(&n); err != nil || n == 0 {
			return invalid("assignee", "Pick an active person.")
		}
	}
	return nil
}

// Create stores a new ticket reported by actor. With an area and no assignee, the area's default assignee is used.
func (s *Service) Create(ctx context.Context, actor int64, f Fields) (int64, error) {
	f.Status = "open"
	if err := s.clean(ctx, &f); err != nil {
		return 0, err
	}
	if f.AreaID.Valid && !f.AssigneeID.Valid {
		_ = s.R.QueryRowContext(ctx, "SELECT default_assignee_id FROM areas WHERE id=?", f.AreaID.Int64).Scan(&f.AssigneeID)
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	var id int64
	err = tx.QueryRowContext(ctx, "INSERT INTO tickets (title, body, status, area_id, priority, assignee_id, reporter_id, created_at, updated_at) "+
		"VALUES (?, ?, 'open', ?, ?, ?, ?, ?, ?) RETURNING id", f.Title, f.Body, f.AreaID, f.Priority, f.AssigneeID, actor, now, now).Scan(&id)
	if err != nil {
		return 0, err
	}
	if err := event(ctx, tx, id, actor, "created", "", "", "", now); err != nil {
		return 0, err
	}
	return id, tx.Commit()
}

// Update applies f if the ticket is still at version; each changed field becomes an events row.
func (s *Service) Update(ctx context.Context, actor, id, version int64, f Fields) error {
	if err := s.clean(ctx, &f); err != nil {
		return err
	}
	cur, err := s.Get(ctx, id)
	if err != nil {
		return err
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, "UPDATE tickets SET title=?, body=?, status=?, area_id=?, priority=?, assignee_id=?, "+
		"version=version+1, updated_at=? WHERE id=? AND version=?", f.Title, f.Body, f.Status, f.AreaID, f.Priority, f.AssigneeID, now, id, version)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return ErrConflict
	}
	changes := []struct{ field, old, new string }{
		{"title", cur.Title, f.Title},
		{"body", cur.Body, f.Body},
		{"status", cur.Status, f.Status},
		{"area", nullInt(cur.AreaID), nullInt(f.AreaID)},
		{"priority", cur.Priority.String, f.Priority.String},
		{"assignee", nullInt(cur.AssigneeID), nullInt(f.AssigneeID)},
	}
	for _, c := range changes {
		if c.old == c.new {
			continue
		}
		kind := "field_changed"
		if c.field == "status" {
			kind = "status_changed"
		}
		old, nw := c.old, c.new
		if c.field == "body" { // the activity log says the description changed; it does not copy it
			old, nw = "", ""
		}
		if err := event(ctx, tx, id, actor, kind, c.field, old, nw, now); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// AddComment stores a comment by actor.
func (s *Service) AddComment(ctx context.Context, actor, id int64, body string) error {
	body = strings.TrimSpace(body)
	switch n := utf8.RuneCountInString(body); {
	case n == 0:
		return invalid("comment", "Write something first.")
	case n > maxComment:
		return invalid("comment", fmt.Sprintf("Keep comments under %d characters.", maxComment))
	}
	if _, err := s.Get(ctx, id); err != nil {
		return err
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	if _, err := tx.ExecContext(ctx, "INSERT INTO comments (ticket_id, author_id, body, created_at) VALUES (?, ?, ?, ?)", id, actor, body, now); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, "UPDATE tickets SET updated_at=? WHERE id=?", now, id); err != nil {
		return err
	}
	if err := event(ctx, tx, id, actor, "commented", "", "", "", now); err != nil {
		return err
	}
	return tx.Commit()
}

func event(ctx context.Context, tx *sql.Tx, ticket, actor int64, kind, field, old, nw, at string) error {
	_, err := tx.ExecContext(ctx, "INSERT INTO events (ticket_id, actor_id, actor_kind, kind, field, old, new, created_at) VALUES (?, ?, 'user', ?, ?, ?, ?, ?)",
		ticket, actor, kind, nullStr(field), nullStr(old), nullStr(nw), at)
	return err
}

func contains(list []string, v string) bool {
	for _, x := range list {
		if x == v {
			return true
		}
	}
	return false
}

func nullInt(v sql.NullInt64) string {
	if !v.Valid {
		return ""
	}
	return strconv.FormatInt(v.Int64, 10)
}

func nullStr(s string) any {
	if s == "" {
		return nil
	}
	return s
}
