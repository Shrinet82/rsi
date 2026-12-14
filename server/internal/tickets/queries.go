package tickets

import (
	"context"
	"database/sql"
	"errors"
	"strings"
)

const ticketCols = "t.id, t.title, t.body, t.status, t.area_id, a.name, t.priority, t.assignee_id, au.name, t.reporter_id, ru.name, " +
	"t.version, t.created_at, t.updated_at FROM tickets t LEFT JOIN areas a ON a.id=t.area_id " +
	"LEFT JOIN users au ON au.id=t.assignee_id JOIN users ru ON ru.id=t.reporter_id"

func scanTicket(sc interface{ Scan(...any) error }) (Ticket, error) {
	var t Ticket
	err := sc.Scan(&t.ID, &t.Title, &t.Body, &t.Status, &t.AreaID, &t.AreaName, &t.Priority, &t.AssigneeID, &t.AssigneeName,
		&t.ReporterID, &t.ReporterName, &t.Version, &t.CreatedAt, &t.UpdatedAt)
	return t, err
}

// Get returns one ticket.
func (s *Service) Get(ctx context.Context, id int64) (Ticket, error) {
	t, err := scanTicket(s.R.QueryRowContext(ctx, "SELECT "+ticketCols+" WHERE t.id=?", id))
	if errors.Is(err, sql.ErrNoRows) {
		return t, ErrNotFound
	}
	return t, err
}

// Entry is one item of a ticket's timeline: a comment or an activity event.
type Entry struct {
	At        string
	ActorName string
	IsAgent   bool
	Comment   string // set for comments
	Kind      string // the event kind for events
	Field     string
	Old, New  string
}

// Timeline merges comments and events, oldest first. The "commented" events are dropped: the comment itself shows.
func (s *Service) Timeline(ctx context.Context, id int64) ([]Entry, error) {
	rows, err := s.R.QueryContext(ctx,
		"SELECT c.created_at, coalesce(u.name, 'Agent'), c.is_agent, c.body, '', '', '', '', 0 AS ord, c.id FROM comments c LEFT JOIN users u ON u.id=c.author_id WHERE c.ticket_id=? "+
			"UNION ALL SELECT e.created_at, coalesce(u.name, CASE e.actor_kind WHEN 'agent' THEN 'Agent' ELSE 'System' END), e.actor_kind='agent', '', e.kind, coalesce(e.field,''), coalesce(e.old,''), coalesce(e.new,''), 1, e.id "+
			"FROM events e LEFT JOIN users u ON u.id=e.actor_id WHERE e.ticket_id=? AND e.kind!='commented' ORDER BY 1, 9 DESC, 10", id, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Entry
	for rows.Next() {
		var e Entry
		var ord, rowID int64
		if err := rows.Scan(&e.At, &e.ActorName, &e.IsAgent, &e.Comment, &e.Kind, &e.Field, &e.Old, &e.New, &ord, &rowID); err != nil {
			return nil, err
		}
		out = append(out, e)
	}
	return out, rows.Err()
}

// Filter narrows the ticket list. Assignee is a user id, "me", "none" or "".
type Filter struct {
	Status   string // a status, "active" (default) or "all"
	AreaID   int64
	Assignee string
	Priority string
	Q        string
	Me       int64
	Limit    int
	Offset   int
}

// List returns one page of tickets, most recently updated first, and the total that match.
func (s *Service) List(ctx context.Context, f Filter) ([]Ticket, int, error) {
	var where []string
	var args []any
	switch {
	case f.Status == "all":
	case contains(Statuses, f.Status):
		where, args = append(where, "t.status=?"), append(args, f.Status)
	default:
		where = append(where, "t.status IN ('open','in_progress','blocked')")
	}
	if f.AreaID > 0 {
		where, args = append(where, "t.area_id=?"), append(args, f.AreaID)
	}
	switch f.Assignee {
	case "":
	case "none":
		where = append(where, "t.assignee_id IS NULL")
	case "me":
		where, args = append(where, "t.assignee_id=?"), append(args, f.Me)
	default:
		where, args = append(where, "CAST(t.assignee_id AS TEXT)=?"), append(args, f.Assignee)
	}
	if contains(Priorities, f.Priority) {
		where, args = append(where, "t.priority=?"), append(args, f.Priority)
	} else if f.Priority == "none" {
		where = append(where, "t.priority IS NULL")
	}
	if q := strings.TrimSpace(f.Q); q != "" {
		like := "%" + strings.NewReplacer(`\`, `\\`, "%", `\%`, "_", `\_`).Replace(q) + "%"
		text := `t.title LIKE ? ESCAPE '\' OR t.body LIKE ? ESCAPE '\'`
		if id, ok := parseKey(q); ok { // "RSI-12" or "12" also finds that ticket by id
			where, args = append(where, "(t.id=? OR "+text+")"), append(args, id, like, like)
		} else {
			where, args = append(where, "("+text+")"), append(args, like, like)
		}
	}
	cond := ""
	if len(where) > 0 {
		cond = " WHERE " + strings.Join(where, " AND ")
	}
	var total int
	if err := s.R.QueryRowContext(ctx, "SELECT count(*) FROM tickets t"+cond, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	if f.Limit <= 0 || f.Limit > 200 {
		f.Limit = 50
	}
	rows, err := s.R.QueryContext(ctx, "SELECT "+ticketCols+cond+" ORDER BY t.updated_at DESC, t.id DESC LIMIT ? OFFSET ?",
		append(args, f.Limit, max(f.Offset, 0))...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	var out []Ticket
	for rows.Next() {
		t, err := scanTicket(rows)
		if err != nil {
			return nil, 0, err
		}
		out = append(out, t)
	}
	return out, total, rows.Err()
}

// parseKey accepts "RSI-12", "rsi-12" or "12".
func parseKey(q string) (int64, bool) {
	q = strings.TrimPrefix(strings.ToUpper(strings.TrimSpace(q)), "RSI-")
	var id int64
	for _, r := range q {
		if r < '0' || r > '9' || id > 1e12 {
			return 0, false
		}
		id = id*10 + int64(r-'0')
	}
	return id, q != ""
}

// MyWork is the home page: my active tickets by status, and unassigned active tickets in areas I am the default for.
type MyWork struct {
	ByStatus   map[string][]Ticket
	Unassigned []Ticket
	Count      int
}

// Work returns MyWork for user.
func (s *Service) Work(ctx context.Context, user int64) (MyWork, error) {
	w := MyWork{ByStatus: map[string][]Ticket{}}
	mine, _, err := s.List(ctx, Filter{Assignee: "me", Me: user, Limit: 200})
	if err != nil {
		return w, err
	}
	for _, t := range mine {
		w.ByStatus[t.Status] = append(w.ByStatus[t.Status], t)
	}
	w.Count = len(mine)
	rows, err := s.R.QueryContext(ctx, "SELECT "+ticketCols+" WHERE t.assignee_id IS NULL AND t.status IN ('open','in_progress','blocked') "+
		"AND a.default_assignee_id=? ORDER BY t.updated_at DESC LIMIT 50", user)
	if err != nil {
		return w, err
	}
	defer rows.Close()
	for rows.Next() {
		t, err := scanTicket(rows)
		if err != nil {
			return w, err
		}
		w.Unassigned = append(w.Unassigned, t)
	}
	return w, rows.Err()
}
