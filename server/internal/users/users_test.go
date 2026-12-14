package users

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/Shrinet82/rsi/server/internal/auth"
	"github.com/Shrinet82/rsi/server/internal/store"
)

var ctx = context.Background()

func setup(t *testing.T) (*Service, int64, *time.Time) {
	t.Helper()
	st, err := store.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	if _, err := st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	clock := time.Now()
	now := func() time.Time { return clock }
	s := &Service{W: st.W, R: st.R, Hasher: auth.NewHasher(auth.Params{Memory: 1024, Time: 1, Threads: 1}),
		Sessions: &auth.Sessions{W: st.W, R: st.R, Now: now}, Now: now}
	var admin int64
	st.W.QueryRow("INSERT INTO users (email, name, role, password_hash, created_at) VALUES ('ana@x.test', 'Ana', 'admin', 'h', ?) RETURNING id", store.Now()).Scan(&admin)
	return s, admin, &clock
}

func TestInviteThenSetPasswordOnce(t *testing.T) {
	s, _, clock := setup(t)
	if _, err := s.Invite(ctx, "not-an-email", "Ben", "member"); err == nil {
		t.Fatal("bad email accepted")
	}
	raw, err := s.Invite(ctx, " Ben@X.test ", "Ben", "member")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := s.Invite(ctx, "ben@x.test", "Ben again", "member"); err == nil {
		t.Fatal("a second account for the same email")
	}
	u, kind, err := s.LinkUser(ctx, raw)
	if err != nil || u.Email != "ben@x.test" || kind != "invite" {
		t.Fatalf("link user %+v %s %v", u, kind, err)
	}
	var invalid *Invalid
	if _, err := s.SetPassword(ctx, raw, "short"); !errors.As(err, &invalid) {
		t.Fatalf("weak password: %v", err)
	}
	if _, err := s.SetPassword(ctx, raw, "tangerine-orbit-74"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.SetPassword(ctx, raw, "tangerine-orbit-75"); !errors.Is(err, auth.ErrTokenInvalid) {
		t.Fatal("an invite link works once")
	}
	late, _ := s.Invite(ctx, "cy@x.test", "Cy", "member")
	*clock = clock.Add(LinkTTL + time.Minute)
	if _, err := s.SetPassword(ctx, late, "tangerine-orbit-74"); !errors.Is(err, auth.ErrTokenInvalid) {
		t.Fatal("an invite link expires after 72 h")
	}
}

func TestResetReplacesOldLinksAndEndsSessions(t *testing.T) {
	s, admin, _ := setup(t)
	raw, _ := s.Invite(ctx, "ben@x.test", "Ben", "member")
	var ben int64
	s.R.QueryRow("SELECT id FROM users WHERE email='ben@x.test'").Scan(&ben)
	again, err := s.ResetLink(ctx, ben)
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := s.LinkUser(ctx, raw); err == nil {
		t.Fatal("a new link must cancel the old one")
	}
	if _, kind, _ := s.LinkUser(ctx, again); kind != "invite" {
		t.Fatal("someone who never set a password gets a fresh invite")
	}
	s.SetPassword(ctx, again, "tangerine-orbit-74")
	sess, _ := s.Sessions.Create(ctx, ben)
	reset, _ := s.ResetLink(ctx, ben)
	if _, kind, _ := s.LinkUser(ctx, reset); kind != "reset" {
		t.Fatal("someone with a password gets a reset link")
	}
	s.SetPassword(ctx, reset, "another-good-pass-1")
	if _, ok, _ := s.Sessions.Lookup(ctx, sess); ok {
		t.Fatal("a password reset ends the person's sessions")
	}
	if _, err := s.ResetLink(ctx, 9999); !errors.Is(err, ErrNotFound) {
		t.Fatal("unknown user")
	}
	_ = admin
}

func TestLastAdminSelfAndSessionRevocation(t *testing.T) {
	s, admin, _ := setup(t)
	if err := s.SetRole(ctx, admin, "member"); !errors.Is(err, ErrLastAdmin) {
		t.Fatalf("demoting the last admin: %v", err)
	}
	if err := s.SetActive(ctx, admin, admin, false); !errors.Is(err, ErrSelf) {
		t.Fatalf("deactivating yourself: %v", err)
	}
	s.Invite(ctx, "ben@x.test", "Ben", "member")
	var ben int64
	s.R.QueryRow("SELECT id FROM users WHERE email='ben@x.test'").Scan(&ben)
	sess, _ := s.Sessions.Create(ctx, ben)
	if err := s.SetRole(ctx, ben, "admin"); err != nil {
		t.Fatal(err)
	}
	if _, ok, _ := s.Sessions.Lookup(ctx, sess); ok {
		t.Fatal("a role change ends the person's sessions")
	}
	if err := s.SetRole(ctx, admin, "member"); err != nil {
		t.Fatal("with another admin, the first may be demoted")
	}
	if err := s.SetActive(ctx, admin, ben, false); !errors.Is(err, ErrLastAdmin) {
		t.Fatal("deactivating the only remaining admin must be refused")
	}
	list, _ := s.List(ctx)
	if len(list) != 2 || list[0].Email != "ben@x.test" || !list[0].Active {
		t.Fatalf("list %+v", list)
	}
}
