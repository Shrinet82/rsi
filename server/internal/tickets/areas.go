package tickets

import (
	"context"
	"database/sql"
	"strings"
	"unicode/utf8"
)

// Area is a routing target with an optional default assignee.
type Area struct {
	ID                  int64
	Name, Description   string
	DefaultAssigneeID   sql.NullInt64
	DefaultAssigneeName sql.NullString
	Archived            bool
	OpenTickets         int
}

// User is a person tickets can be assigned to.
type User struct {
	ID          int64
	Name, Email string
}

// Areas lists areas by name; archived ones only when asked.
func (s *Service) Areas(ctx context.Context, withArchived bool) ([]Area, error) {
	q := "SELECT a.id, a.name, a.description, a.default_assignee_id, u.name, a.archived, " +
		"(SELECT count(*) FROM tickets t WHERE t.area_id=a.id AND t.status IN ('open','in_progress','blocked')) " +
		"FROM areas a LEFT JOIN users u ON u.id=a.default_assignee_id"
	if !withArchived {
		q += " WHERE a.archived=0"
	}
	rows, err := s.R.QueryContext(ctx, q+" ORDER BY a.archived, a.name COLLATE NOCASE")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Area
	for rows.Next() {
		var a Area
		if err := rows.Scan(&a.ID, &a.Name, &a.Description, &a.DefaultAssigneeID, &a.DefaultAssigneeName, &a.Archived, &a.OpenTickets); err != nil {
			return nil, err
		}
		out = append(out, a)
	}
	return out, rows.Err()
}

// Users lists active people by name.
func (s *Service) Users(ctx context.Context) ([]User, error) {
	rows, err := s.R.QueryContext(ctx, "SELECT id, name, email FROM users WHERE active=1 ORDER BY name COLLATE NOCASE")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []User
	for rows.Next() {
		var u User
		if err := rows.Scan(&u.ID, &u.Name, &u.Email); err != nil {
			return nil, err
		}
		out = append(out, u)
	}
	return out, rows.Err()
}

// SaveArea creates (id 0) or updates an area. A rename or archive bumps meta.corpus_version, because the brain's
// corpus carries area names (product_design.md section 4).
func (s *Service) SaveArea(ctx context.Context, id int64, name, description string, assignee sql.NullInt64, archived bool) (int64, error) {
	name, description = strings.TrimSpace(name), strings.TrimSpace(description)
	switch {
	case name == "" || utf8.RuneCountInString(name) > 40:
		return 0, invalid("name", "Area names need 1 to 40 characters.")
	case strings.ContainsAny(name, "\n\r\t"):
		return 0, invalid("name", "Area names are one line.")
	case utf8.RuneCountInString(description) > 200:
		return 0, invalid("description", "Keep the description under 200 characters.")
	}
	if assignee.Valid {
		var n int
		if err := s.R.QueryRowContext(ctx, "SELECT count(*) FROM users WHERE id=? AND active=1", assignee.Int64).Scan(&n); err != nil || n == 0 {
			return 0, invalid("assignee", "Pick an active person.")
		}
	}
	var taken int
	_ = s.R.QueryRowContext(ctx, "SELECT count(*) FROM areas WHERE name=? COLLATE NOCASE AND id!=?", name, id).Scan(&taken)
	if taken > 0 {
		return 0, invalid("name", "Another area already has this name.")
	}
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	bump := false
	if id == 0 {
		err = tx.QueryRowContext(ctx, "INSERT INTO areas (name, description, default_assignee_id, archived, created_at) VALUES (?, ?, ?, ?, ?) RETURNING id",
			name, description, assignee, archived, s.ts()).Scan(&id)
		if err != nil {
			return 0, err
		}
	} else {
		var oldName string
		var oldArchived bool
		if err := tx.QueryRowContext(ctx, "SELECT name, archived FROM areas WHERE id=?", id).Scan(&oldName, &oldArchived); err != nil {
			return 0, ErrNotFound
		}
		bump = oldName != name || oldArchived != archived
		if _, err := tx.ExecContext(ctx, "UPDATE areas SET name=?, description=?, default_assignee_id=?, archived=? WHERE id=?",
			name, description, assignee, archived, id); err != nil {
			return 0, err
		}
	}
	if bump {
		if _, err := tx.ExecContext(ctx, "UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='corpus_version'"); err != nil {
			return 0, err
		}
	}
	return id, tx.Commit()
}
