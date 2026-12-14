// Package store opens the SQLite database, runs the embedded migrations and makes backups
// (product_design.md section 5). Writes go through one connection; reads use a separate query-only pool.
package store

import (
	"context"
	"crypto/rand"
	"database/sql"
	"embed"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	_ "modernc.org/sqlite" // registers the "sqlite" driver
)

// TimeFormat is how every timestamp is stored: UTC text that sorts correctly as a string.
const TimeFormat = "2006-01-02T15:04:05.000Z"

const (
	minSQLite   = "3.45.0"
	keepBackups = 10
)

//go:embed migrations/*.sql
var migrationFiles embed.FS

// Store holds the writer (one connection) and the reader pool.
type Store struct {
	W    *sql.DB
	R    *sql.DB
	path string
}

// Now returns the current time in TimeFormat.
func Now() string { return time.Now().UTC().Format(TimeFormat) }

// Open opens rsi.db in dataDir and checks the SQLite version and foreign-key enforcement.
func Open(ctx context.Context, dataDir string) (*Store, error) {
	if err := os.MkdirAll(dataDir, 0o750); err != nil {
		return nil, fmt.Errorf("data dir: %w", err)
	}
	path := filepath.Join(dataDir, "rsi.db")
	common := "_pragma=busy_timeout(5000)&_pragma=foreign_keys(1)"
	w, err := sql.Open("sqlite", "file:"+path+"?_txlock=immediate&"+common+"&_pragma=journal_mode(WAL)&_pragma=synchronous(NORMAL)")
	if err != nil {
		return nil, err
	}
	w.SetMaxOpenConns(1)
	r, err := sql.Open("sqlite", "file:"+path+"?"+common+"&_pragma=query_only(1)")
	if err != nil {
		w.Close()
		return nil, err
	}
	r.SetMaxOpenConns(8)
	s := &Store{W: w, R: r, path: path}
	if err := s.check(ctx); err != nil {
		s.Close()
		return nil, err
	}
	return s, nil
}

// Close closes both pools.
func (s *Store) Close() error { return errors.Join(s.R.Close(), s.W.Close()) }

func (s *Store) check(ctx context.Context) error {
	var version string
	var fk int
	if err := s.W.QueryRowContext(ctx, "SELECT sqlite_version()").Scan(&version); err != nil {
		return fmt.Errorf("sqlite: %w", err)
	}
	if versionLess(version, minSQLite) {
		return fmt.Errorf("sqlite %s is older than the required %s", version, minSQLite)
	}
	for _, db := range []*sql.DB{s.W, s.R} {
		if err := db.QueryRowContext(ctx, "PRAGMA foreign_keys").Scan(&fk); err != nil || fk != 1 {
			return fmt.Errorf("foreign keys are not enforced (%v)", err)
		}
	}
	return nil
}

// SchemaVersion returns the applied migration number, 0 for a database without the meta table.
func (s *Store) SchemaVersion(ctx context.Context) (int, error) {
	var n int
	err := s.W.QueryRowContext(ctx, "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='meta'").Scan(&n)
	if err != nil || n == 0 {
		return 0, err
	}
	var v string
	switch err := s.W.QueryRowContext(ctx, "SELECT value FROM meta WHERE key='schema_version'").Scan(&v); {
	case errors.Is(err, sql.ErrNoRows):
		return 0, nil
	case err != nil:
		return 0, err
	}
	return strconv.Atoi(v)
}

// Migrate applies the embedded migrations that are newer than the database. It returns the versions applied.
func (s *Store) Migrate(ctx context.Context) ([]int, error) {
	sub, err := fs.Sub(migrationFiles, "migrations")
	if err != nil {
		return nil, err
	}
	return s.migrate(ctx, sub)
}

type migration struct {
	version int
	name    string
}

func (s *Store) migrate(ctx context.Context, fsys fs.FS) ([]int, error) {
	entries, err := fs.ReadDir(fsys, ".")
	if err != nil {
		return nil, err
	}
	var all []migration
	for _, e := range entries {
		num, _, ok := strings.Cut(e.Name(), "_")
		v, err := strconv.Atoi(num)
		if !ok || err != nil || !strings.HasSuffix(e.Name(), ".sql") {
			return nil, fmt.Errorf("migration %q is not named NNNN_name.sql", e.Name())
		}
		all = append(all, migration{v, e.Name()})
	}
	sort.Slice(all, func(i, j int) bool { return all[i].version < all[j].version })

	current, err := s.SchemaVersion(ctx)
	if err != nil {
		return nil, err
	}
	var applied []int
	for _, m := range all {
		if m.version <= current {
			continue
		}
		if current > 0 && len(applied) == 0 { // an existing database: back it up once before changing it
			if _, err := s.Backup(ctx); err != nil {
				return applied, fmt.Errorf("backup before migration %d: %w", m.version, err)
			}
		}
		body, err := fs.ReadFile(fsys, m.name)
		if err != nil {
			return applied, err
		}
		if err := s.apply(ctx, m.version, string(body)); err != nil {
			return applied, fmt.Errorf("migration %s: %w", m.name, err)
		}
		applied = append(applied, m.version)
		current = m.version
	}
	return applied, nil
}

// apply runs one migration file and records its version in one transaction; the first one also sets db_id.
func (s *Store) apply(ctx context.Context, version int, body string) error {
	tx, err := s.W.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() //nolint:errcheck // a no-op after Commit
	if _, err := tx.ExecContext(ctx, body); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "+
		"ON CONFLICT (key) DO UPDATE SET value = excluded.value", strconv.Itoa(version)); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO meta (key, value) VALUES ('db_id', ?), ('corpus_version', '0') "+
		"ON CONFLICT (key) DO NOTHING", newID()); err != nil {
		return err
	}
	return tx.Commit()
}

// Backup writes an online copy to <data>/backups/rsi-<UTC time>.db and keeps the newest ten.
func (s *Store) Backup(ctx context.Context) (string, error) {
	dir := filepath.Join(filepath.Dir(s.path), "backups")
	if err := os.MkdirAll(dir, 0o750); err != nil {
		return "", err
	}
	dst := filepath.Join(dir, "rsi-"+time.Now().UTC().Format("20060102-150405.000000000")+".db")
	if _, err := s.W.ExecContext(ctx, "VACUUM INTO ?", dst); err != nil {
		return "", err
	}
	old, err := filepath.Glob(filepath.Join(dir, "rsi-*.db"))
	if err != nil {
		return dst, err
	}
	sort.Strings(old)
	for len(old) > keepBackups {
		if err := os.Remove(old[0]); err != nil {
			return dst, err
		}
		old = old[1:]
	}
	return dst, nil
}

func newID() string {
	b := make([]byte, 16)
	_, _ = rand.Read(b) // crypto/rand.Read never fails on supported platforms
	return hex.EncodeToString(b)
}

// versionLess compares dotted numeric versions.
func versionLess(a, b string) bool {
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(pa) || i < len(pb); i++ {
		var x, y int
		if i < len(pa) {
			x, _ = strconv.Atoi(pa[i])
		}
		if i < len(pb) {
			y, _ = strconv.Atoi(pb[i])
		}
		if x != y {
			return x < y
		}
	}
	return false
}

// Restore replaces <dataDir>/rsi.db with a backup. Run it only while the server is stopped
// (`docker compose run --rm rsi-server restore /data/backups/<file>`). The current database is backed up first; the
// restored copy gets a new db_id and a higher corpus_version, so the brain never serves a stale corpus, and its
// leftover running jobs are requeued.
func Restore(ctx context.Context, dataDir, src string) (string, error) {
	probe, err := sql.Open("sqlite", "file:"+src+"?mode=ro")
	if err != nil {
		return "", err
	}
	var version string
	err = probe.QueryRowContext(ctx, "SELECT value FROM meta WHERE key='schema_version'").Scan(&version)
	probe.Close()
	if err != nil {
		return "", fmt.Errorf("%s is not an RSI database: %w", src, err)
	}
	path := filepath.Join(dataDir, "rsi.db")
	var saved string
	if _, err := os.Stat(path); err == nil {
		cur, err := Open(ctx, dataDir)
		if err != nil {
			return "", err
		}
		saved, err = cur.Backup(ctx)
		cur.Close()
		if err != nil {
			return "", fmt.Errorf("backing up the current database first: %w", err)
		}
	}
	data, err := os.ReadFile(src)
	if err != nil {
		return "", err
	}
	tmp := path + ".restoring"
	if err := os.WriteFile(tmp, data, 0o640); err != nil {
		return "", err
	}
	for _, suffix := range []string{"-wal", "-shm"} {
		if err := os.Remove(path + suffix); err != nil && !errors.Is(err, os.ErrNotExist) {
			return "", err
		}
	}
	if err := os.Rename(tmp, path); err != nil {
		return "", err
	}
	st, err := Open(ctx, dataDir)
	if err != nil {
		return saved, err
	}
	defer st.Close()
	if _, err := st.W.ExecContext(ctx, "UPDATE meta SET value=? WHERE key='db_id'", newID()); err != nil {
		return saved, err
	}
	if _, err := st.W.ExecContext(ctx, "UPDATE meta SET value=CAST(value AS INTEGER)+1000 WHERE key='corpus_version'"); err != nil {
		return saved, err
	}
	var hasJobs int
	_ = st.W.QueryRowContext(ctx, "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='jobs'").Scan(&hasJobs)
	if hasJobs == 1 {
		if _, err := st.W.ExecContext(ctx, "UPDATE jobs SET state='queued', lease_id=NULL, lease_until=NULL WHERE state='running'"); err != nil {
			return saved, err
		}
	}
	return saved, nil
}
