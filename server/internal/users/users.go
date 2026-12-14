// Package users manages accounts after the first admin (product_design.md Draft 3 sections 6 and 10): invites,
// admin-made password reset links, role changes and deactivation. Every change of who can do what ends the user's
// sessions, and the last active admin can never be removed or demoted.
package users

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net/mail"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/store"
)

// LinkTTL is how long invite and reset links stay valid.
const LinkTTL = 72 * time.Hour

// Errors people see.
var (
	ErrLastAdmin = errors.New("RSI needs at least one active admin: make someone else an admin first")
	ErrSelf      = errors.New("you cannot deactivate your own account")
	ErrNotFound  = errors.New("no such person")
)

// Invalid names the field to fix.
type Invalid struct{ Msg string }

func (e *Invalid) Error() string { return e.Msg }

// User is one account as the admin page lists it.
type User struct {
	ID                  int64
	Email, Name, Role   string
	Active, HasPassword bool
	CreatedAt           string
	LastSeen            sql.NullString
}

// Service works on the store.
type Service struct {
	W, R     *sql.DB
	Hasher   *auth.Hasher
	Sessions *auth.Sessions
	Now      func() time.Time
}

func (s *Service) ts(d time.Duration) string { return s.Now().Add(d).UTC().Format(store.TimeFormat) }

// List returns every account, admins first.
func (s *Service) List(ctx context.Context) ([]User, error) {
	rows, err := s.R.QueryContext(ctx, "SELECT u.id, u.email, u.name, u.role, u.active, u.password_hash IS NOT NULL, u.created_at, "+
		"(SELECT max(last_seen) FROM sessions WHERE user_id=u.id) FROM users u ORDER BY u.active DESC, u.role='admin' DESC, u.name COLLATE NOCASE")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []User
	for rows.Next() {
		var u User
		if err := rows.Scan(&u.ID, &u.Email, &u.Name, &u.Role, &u.Active, &u.HasPassword, &u.CreatedAt, &u.LastSeen); err != nil {
			return nil, err
		}
		out = append(out, u)
	}
	return out, rows.Err()
}

// Invite creates an account without a password and returns a one-time link token (valid 72 h) for the person to
// choose one.
func (s *Service) Invite(ctx context.Context, email, name, role string) (string, error) {
	email, name = strings.ToLower(strings.TrimSpace(email)), strings.TrimSpace(name)
	if addr, err := mail.ParseAddress(email); err != nil || addr.Address != email {
		return "", &Invalid{"Enter a valid email address."}
	}
	if name == "" || utf8.RuneCountInString(name) > 100 {
		return "", &Invalid{"Enter a name (up to 100 characters)."}
	}
	if role != "admin" && role != "member" {
		return "", &Invalid{"Pick a role."}
	}
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return "", err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	var id int64
	err = tx.QueryRowContext(ctx, "INSERT INTO users (email, name, role, created_at) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING id",
		email, name, role, s.ts(0)).Scan(&id)
	if errors.Is(err, sql.ErrNoRows) {
		return "", &Invalid{"Someone with this email already has an account."}
	}
	if err != nil {
		return "", err
	}
	raw, err := s.link(ctx, tx, id, "invite")
	if err != nil {
		return "", err
	}
	return raw, tx.Commit()
}

// ResetLink makes a one-time password link for an existing person (an admin sends it to them).
func (s *Service) ResetLink(ctx context.Context, id int64) (string, error) {
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return "", err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	var hasPassword bool
	if err := tx.QueryRowContext(ctx, "SELECT password_hash IS NOT NULL FROM users WHERE id=? AND active=1", id).Scan(&hasPassword); err != nil {
		return "", ErrNotFound
	}
	kind := "reset"
	if !hasPassword {
		kind = "invite" // a person who never accepted the invite gets a fresh invite
	}
	raw, err := s.link(ctx, tx, id, kind)
	if err != nil {
		return "", err
	}
	return raw, tx.Commit()
}

// link replaces any unused invite or reset link of the user with a new one.
func (s *Service) link(ctx context.Context, tx *sql.Tx, id int64, kind string) (string, error) {
	if _, err := tx.ExecContext(ctx, "DELETE FROM one_time_tokens WHERE user_id=? AND kind IN ('invite','reset') AND used_at IS NULL", id); err != nil {
		return "", err
	}
	raw, hash := auth.NewSecret()
	_, err := tx.ExecContext(ctx, "INSERT INTO one_time_tokens (token_hash, kind, user_id, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
		hash, kind, id, s.ts(LinkTTL), s.ts(0))
	return raw, err
}

// LinkUser returns who an unused invite or reset link is for, without using it (to show the form).
func (s *Service) LinkUser(ctx context.Context, raw string) (User, string, error) {
	var u User
	var kind string
	err := s.R.QueryRowContext(ctx, "SELECT u.id, u.email, u.name, t.kind FROM one_time_tokens t JOIN users u ON u.id=t.user_id "+
		"WHERE t.token_hash=? AND t.kind IN ('invite','reset') AND t.used_at IS NULL AND t.expires_at>? AND u.active=1",
		auth.HashSecret(raw), s.ts(0)).Scan(&u.ID, &u.Email, &u.Name, &kind)
	if err != nil {
		return u, "", auth.ErrTokenInvalid
	}
	return u, kind, nil
}

// SetPassword uses an invite or reset link: it checks the password policy, stores the hash and ends every other
// session of the person.
func (s *Service) SetPassword(ctx context.Context, raw, password string) (int64, error) {
	u, _, err := s.LinkUser(ctx, raw)
	if err != nil {
		return 0, err
	}
	if err := auth.CheckPolicy(password, u.Email); err != nil {
		return 0, &Invalid{strings.TrimPrefix(err.Error(), auth.ErrWeakPassword.Error()+": ")}
	}
	hash, err := s.Hasher.Hash(password)
	if err != nil {
		return 0, err
	}
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	for _, kind := range []string{"invite", "reset"} {
		if id, err := auth.ConsumeToken(ctx, tx, raw, kind, s.Now()); err == nil && id.Int64 == u.ID {
			if _, err := tx.ExecContext(ctx, "UPDATE users SET password_hash=? WHERE id=?", hash, u.ID); err != nil {
				return 0, err
			}
			if _, err := tx.ExecContext(ctx, "DELETE FROM sessions WHERE user_id=?", u.ID); err != nil {
				return 0, err
			}
			return u.ID, tx.Commit()
		}
	}
	return 0, auth.ErrTokenInvalid
}

// SetRole changes a role and ends the person's sessions, so the new rights apply at once.
func (s *Service) SetRole(ctx context.Context, id int64, role string) error {
	if role != "admin" && role != "member" {
		return &Invalid{"Pick a role."}
	}
	return s.change(ctx, id, "UPDATE users SET role=? WHERE id=?", role, role != "admin")
}

// SetActive turns an account on or off; turning it off ends its sessions. Nobody can deactivate themselves.
func (s *Service) SetActive(ctx context.Context, actor, id int64, active bool) error {
	if !active && actor == id {
		return ErrSelf
	}
	return s.change(ctx, id, "UPDATE users SET active=? WHERE id=?", active, !active)
}

// change runs an update on one user, refuses one that would leave no active admin, and ends the user's sessions.
func (s *Service) change(ctx context.Context, id int64, q string, v any, removesAdmin bool) error {
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	res, err := tx.ExecContext(ctx, q, v, id)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return ErrNotFound
	}
	if removesAdmin {
		var admins int
		if err := tx.QueryRowContext(ctx, "SELECT count(*) FROM users WHERE role='admin' AND active=1").Scan(&admins); err != nil {
			return err
		}
		if admins == 0 {
			return ErrLastAdmin
		}
	}
	if _, err := tx.ExecContext(ctx, "DELETE FROM sessions WHERE user_id=?", id); err != nil {
		return err
	}
	return tx.Commit()
}

// Describe is for logs: "ana@example.com (admin)".
func (u User) Describe() string { return fmt.Sprintf("%s (%s)", u.Email, u.Role) }
