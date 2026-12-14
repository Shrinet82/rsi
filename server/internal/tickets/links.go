package tickets

import (
	"context"
	"errors"
	"strconv"
)

// LinkKinds that can be created, as stored (from -> to).
var LinkKinds = []string{"relates", "blocks", "duplicates", "parent_of"}

// LinkChoices are what the "add link" menu offers, phrased from this ticket's side. "blocked_by" and "child_of"
// are stored reversed.
var LinkChoices = []struct{ Value, Label string }{
	{"relates", "Relates to"}, {"blocks", "Blocks"}, {"blocked_by", "Is blocked by"},
	{"duplicates", "Duplicates"}, {"parent_of", "Is parent of"}, {"child_of", "Is child of"},
}

// Link is one link seen from a ticket's page.
type Link struct {
	Kind        string // stored kind
	Outgoing    bool   // this ticket is the stored "from"
	Label       string // as read from this ticket: "Blocks", "Blocked by", ...
	OtherID     int64
	OtherTitle  string
	OtherStatus string
}

// OtherKey is the linked ticket's id as people quote it.
func (l Link) OtherKey() string { return "RSI-" + strconv.FormatInt(l.OtherID, 10) }

func label(kind string, outgoing bool) string {
	switch kind {
	case "blocks":
		if outgoing {
			return "Blocks"
		}
		return "Blocked by"
	case "duplicates":
		if outgoing {
			return "Duplicates"
		}
		return "Duplicated by"
	case "parent_of":
		if outgoing {
			return "Parent of"
		}
		return "Child of"
	default:
		return "Relates to"
	}
}

// Links returns a ticket's links in both directions, grouped by label order.
func (s *Service) Links(ctx context.Context, id int64) ([]Link, error) {
	rows, err := s.R.QueryContext(ctx, "SELECT l.kind, 1, t.id, t.title, t.status FROM ticket_links l JOIN tickets t ON t.id=l.to_id WHERE l.from_id=? "+
		"UNION ALL SELECT l.kind, 0, t.id, t.title, t.status FROM ticket_links l JOIN tickets t ON t.id=l.from_id WHERE l.to_id=? ORDER BY 1, 2 DESC, 3", id, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Link
	for rows.Next() {
		var l Link
		if err := rows.Scan(&l.Kind, &l.Outgoing, &l.OtherID, &l.OtherTitle, &l.OtherStatus); err != nil {
			return nil, err
		}
		l.Label = label(l.Kind, l.Outgoing)
		out = append(out, l)
	}
	return out, rows.Err()
}

// normalize turns a menu choice into the stored (from, to, kind).
func normalize(id, other int64, choice string) (int64, int64, string, error) {
	switch choice {
	case "blocked_by":
		return other, id, "blocks", nil
	case "child_of":
		return other, id, "parent_of", nil
	case "relates":
		if other < id { // one stored row per related pair, whichever page it was added from
			return other, id, "relates", nil
		}
		return id, other, "relates", nil
	case "blocks", "duplicates", "parent_of":
		return id, other, choice, nil
	}
	return 0, 0, "", invalid("link", "Pick a kind of link.")
}

// AddLink links ticket id to other with a menu choice.
func (s *Service) AddLink(ctx context.Context, actor, id, other int64, choice string) error {
	if id == other {
		return invalid("link", "A ticket cannot link to itself.")
	}
	from, to, kind, err := normalize(id, other, choice)
	if err != nil {
		return err
	}
	if _, err := s.Get(ctx, other); errors.Is(err, ErrNotFound) {
		return invalid("link", "There is no ticket RSI-"+strconv.FormatInt(other, 10)+".")
	} else if err != nil {
		return err
	}
	var reverse int // a parent_of or blocks cycle of two is a mistake, not a relationship
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM ticket_links WHERE from_id=? AND to_id=? AND kind=?", to, from, kind).Scan(&reverse)
	if reverse > 0 && kind != "relates" {
		return invalid("link", "The opposite link already exists.")
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, "INSERT INTO ticket_links (from_id, to_id, kind, created_by, created_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
		from, to, kind, actor, now)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return invalid("link", "These tickets are already linked that way.")
	}
	for _, t := range []int64{from, to} {
		if err := event(ctx, tx, t, actor, "linked", "link", "", linkText(t, from, to, kind), now); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// RemoveLink deletes one stored link touching ticket id.
func (s *Service) RemoveLink(ctx context.Context, actor, id, from, to int64, kind string) error {
	if id != from && id != to {
		return ErrNotFound
	}
	now := s.ts()
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, "DELETE FROM ticket_links WHERE from_id=? AND to_id=? AND kind=?", from, to, kind)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return ErrNotFound
	}
	for _, t := range []int64{from, to} {
		if err := event(ctx, tx, t, actor, "unlinked", "link", linkText(t, from, to, kind), "", now); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// linkText describes a link from ticket t's side, e.g. "Blocked by RSI-3".
func linkText(t, from, to int64, kind string) string {
	if t == from {
		return label(kind, true) + " RSI-" + strconv.FormatInt(to, 10)
	}
	return label(kind, false) + " RSI-" + strconv.FormatInt(from, 10)
}
