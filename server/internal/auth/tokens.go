package auth

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

// SetupTTL is how long a setup link stays valid.
const SetupTTL = 24 * time.Hour

// ErrTokenInvalid covers unknown, used, expired and wrong-kind tokens alike (no oracle for which).
var ErrTokenInvalid = errors.New("this link is invalid, used or expired")

// NewSecret returns a random 32-byte value as URL-safe text and its SHA-256 hash (what is stored).
func NewSecret() (raw, hash string) {
	b := make([]byte, 32)
	_, _ = rand.Read(b) // crypto/rand.Read never fails on supported platforms
	raw = base64.RawURLEncoding.EncodeToString(b)
	return raw, HashSecret(raw)
}

// HashSecret is the stored form of a token or session id.
func HashSecret(raw string) string {
	sum := sha256.Sum256([]byte(raw))
	return hex.EncodeToString(sum[:])
}

// AdminExists reports whether an active admin account exists.
func AdminExists(ctx context.Context, db *sql.DB) (bool, error) {
	var n int
	err := db.QueryRowContext(ctx, "SELECT count(*) FROM users WHERE role='admin' AND active=1").Scan(&n)
	return n > 0, err
}

// NewSetupToken deletes every unused setup token and creates a fresh one valid for SetupTTL.
func NewSetupToken(ctx context.Context, w *sql.DB, now time.Time) (string, error) {
	raw, hash := NewSecret()
	tx, err := w.BeginTx(ctx, nil)
	if err != nil {
		return "", err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	if _, err := tx.ExecContext(ctx, "DELETE FROM one_time_tokens WHERE kind='setup' AND used_at IS NULL"); err != nil {
		return "", err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO one_time_tokens (token_hash, kind, expires_at, created_at) VALUES (?, 'setup', ?, ?)",
		hash, now.Add(SetupTTL).UTC().Format(store.TimeFormat), now.UTC().Format(store.TimeFormat)); err != nil {
		return "", err
	}
	return raw, tx.Commit()
}

// ConsumeToken marks a valid, unused, unexpired token of kind as used, inside tx. It returns the token's user id, if any.
func ConsumeToken(ctx context.Context, tx *sql.Tx, raw, kind string, now time.Time) (sql.NullInt64, error) {
	var user sql.NullInt64
	ts := now.UTC().Format(store.TimeFormat)
	err := tx.QueryRowContext(ctx, "UPDATE one_time_tokens SET used_at=? WHERE token_hash=? AND kind=? AND used_at IS NULL AND expires_at>? "+
		"RETURNING user_id", ts, HashSecret(raw), kind, ts).Scan(&user)
	if errors.Is(err, sql.ErrNoRows) {
		return user, ErrTokenInvalid
	}
	return user, err
}

// TokenUsable reports whether a token could be consumed now (for showing the form before the POST).
func TokenUsable(ctx context.Context, db *sql.DB, raw, kind string, now time.Time) bool {
	var n int
	_ = db.QueryRowContext(ctx, "SELECT count(*) FROM one_time_tokens WHERE token_hash=? AND kind=? AND used_at IS NULL AND expires_at>?",
		HashSecret(raw), kind, now.UTC().Format(store.TimeFormat)).Scan(&n)
	return n == 1
}
