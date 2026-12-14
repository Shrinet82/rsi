package store

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"testing/fstest"
)

func open(t *testing.T, dir string) *Store {
	t.Helper()
	s, err := Open(context.Background(), dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { s.Close() })
	return s
}

func TestMigrateFreshCreatesV1(t *testing.T) {
	ctx := context.Background()
	s := open(t, t.TempDir())
	files, _ := migrationFiles.ReadDir("migrations")
	applied, err := s.Migrate(ctx)
	if err != nil || len(applied) != len(files) || applied[0] != 1 {
		t.Fatalf("applied %v of %d files, err %v", applied, len(files), err)
	}
	if v, _ := s.SchemaVersion(ctx); v != len(files) {
		t.Fatalf("schema version %d, want %d", v, len(files))
	}
	var dbID, corpus string
	s.R.QueryRow("SELECT value FROM meta WHERE key='db_id'").Scan(&dbID)
	s.R.QueryRow("SELECT value FROM meta WHERE key='corpus_version'").Scan(&corpus)
	if len(dbID) != 32 || corpus != "0" {
		t.Fatalf("db_id %q corpus_version %q", dbID, corpus)
	}
	if b, _ := filepath.Glob(filepath.Join(filepath.Dir(s.path), "backups", "*.db")); len(b) != 0 {
		t.Fatalf("a fresh database must not be backed up: %v", b)
	}
}

func TestMigrateIsIdempotent(t *testing.T) {
	ctx := context.Background()
	s := open(t, t.TempDir())
	if _, err := s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	var dbID1, dbID2 string
	s.R.QueryRow("SELECT value FROM meta WHERE key='db_id'").Scan(&dbID1)
	applied, err := s.Migrate(ctx)
	s.R.QueryRow("SELECT value FROM meta WHERE key='db_id'").Scan(&dbID2)
	if err != nil || len(applied) != 0 || dbID1 != dbID2 {
		t.Fatalf("second run applied %v, err %v, db_id %s -> %s", applied, err, dbID1, dbID2)
	}
}

func TestMigrateBacksUpNonEmptyAndRollsBackAFailedFile(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	s := open(t, dir)
	if _, err := s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := s.W.Exec("INSERT INTO users (email, name, role, created_at) VALUES ('a@x.test', 'A', 'admin', ?)", Now()); err != nil {
		t.Fatal(err)
	}
	files, _ := migrationFiles.ReadDir("migrations")
	next := fstest.MapFS{}
	for _, f := range files {
		body, _ := os.ReadFile("migrations/" + f.Name())
		next[f.Name()] = &fstest.MapFile{Data: body}
	}
	n := len(files)
	next[fmt.Sprintf("%04d_more.sql", n+1)] = &fstest.MapFile{Data: []byte("CREATE TABLE extra (id INTEGER PRIMARY KEY);")}
	next[fmt.Sprintf("%04d_bad.sql", n+2)] = &fstest.MapFile{Data: []byte("CREATE TABLE half (id INTEGER); THIS IS NOT SQL;")}
	applied, err := s.migrate(ctx, next)
	if err == nil || len(applied) != 1 || applied[0] != n+1 {
		t.Fatalf("applied %v, err %v", applied, err)
	}
	if v, _ := s.SchemaVersion(ctx); v != n+1 {
		t.Fatalf("schema version %d, want %d after the failed file", v, n+1)
	}
	var half int
	s.R.QueryRow("SELECT count(*) FROM sqlite_master WHERE name='half'").Scan(&half)
	if half != 0 {
		t.Fatal("the failed migration was not rolled back")
	}
	backups, _ := filepath.Glob(filepath.Join(dir, "backups", "rsi-*.db"))
	if len(backups) != 1 {
		t.Fatalf("want exactly one backup before the migrations, got %v", backups)
	}
	b, err := Open(ctx, filepath.Join(dir, "restorecheck"))
	if err != nil {
		t.Fatal(err)
	}
	defer b.Close()
	var users int
	b.W.Exec("ATTACH DATABASE ? AS bk", backups[0])
	b.W.QueryRow("SELECT count(*) FROM bk.users").Scan(&users)
	if users != 1 {
		t.Fatalf("backup has %d users, want 1", users)
	}
}

func TestForeignKeysOn(t *testing.T) {
	ctx := context.Background()
	s := open(t, t.TempDir())
	if _, err := s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	_, err := s.W.Exec("INSERT INTO sessions (id_hash, user_id, csrf, created_at, last_seen) VALUES ('h', 999, 'c', ?, ?)", Now(), Now())
	if err == nil {
		t.Fatal("a session for a missing user was accepted: foreign keys are off")
	}
	if _, err := s.R.Exec("CREATE TABLE nope (id INTEGER)"); err == nil {
		t.Fatal("the reader pool accepted a write")
	}
}

func TestBackupKeepsTen(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	s := open(t, dir)
	if _, err := s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 12; i++ {
		if _, err := s.Backup(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if b, _ := filepath.Glob(filepath.Join(dir, "backups", "rsi-*.db")); len(b) != keepBackups {
		t.Fatalf("kept %d backups, want %d", len(b), keepBackups)
	}
}

func TestVersionLess(t *testing.T) {
	for _, c := range []struct {
		a, b string
		less bool
	}{{"3.44.2", "3.45.0", true}, {"3.45.0", "3.45.0", false}, {"3.50.1", "3.45.0", false}, {"3.9", "3.45", true}} {
		if versionLess(c.a, c.b) != c.less {
			t.Errorf("versionLess(%s, %s) != %v", c.a, c.b, c.less)
		}
	}
}

func TestRestoreReplacesTheDatabaseWithANewIdentity(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	s, err := Open(ctx, dir)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	s.W.Exec("INSERT INTO users (email, name, role, created_at) VALUES ('a@x.test', 'A', 'admin', ?)", Now())
	backup, _ := s.Backup(ctx)
	var oldID string
	s.R.QueryRow("SELECT value FROM meta WHERE key='db_id'").Scan(&oldID)
	s.W.Exec("INSERT INTO users (email, name, role, created_at) VALUES ('b@x.test', 'B', 'member', ?)", Now())
	s.Close()

	if _, err := Restore(ctx, dir, filepath.Join(dir, "nope.db")); err == nil {
		t.Fatal("a missing or foreign file must be refused")
	}
	saved, err := Restore(ctx, dir, backup)
	if err != nil || saved == "" {
		t.Fatalf("restore: %v (saved %q)", err, saved)
	}
	r, _ := Open(ctx, dir)
	defer r.Close()
	var users int
	var newID, corpus string
	r.R.QueryRow("SELECT count(*) FROM users").Scan(&users)
	r.R.QueryRow("SELECT value FROM meta WHERE key='db_id'").Scan(&newID)
	r.R.QueryRow("SELECT value FROM meta WHERE key='corpus_version'").Scan(&corpus)
	if users != 1 || newID == oldID || corpus != "1000" {
		t.Fatalf("restored users=%d db_id changed=%v corpus=%s", users, newID != oldID, corpus)
	}
}
