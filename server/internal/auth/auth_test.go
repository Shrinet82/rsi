package auth

import (
	"context"
	"errors"
	"net"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/Shrinet82/rsi/server/internal/store"
)

var fast = Params{Memory: 1024, Time: 1, Threads: 1}

func db(t *testing.T) *store.Store {
	t.Helper()
	st, err := store.Open(context.Background(), t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	if _, err := st.Migrate(context.Background()); err != nil {
		t.Fatal(err)
	}
	return st
}

func addUser(t *testing.T, st *store.Store, email string) int64 {
	t.Helper()
	var id int64
	if err := st.W.QueryRow("INSERT INTO users (email, name, role, created_at) VALUES (?, 'U', 'member', ?) RETURNING id",
		email, store.Now()).Scan(&id); err != nil {
		t.Fatal(err)
	}
	return id
}

func TestPasswordPolicy(t *testing.T) {
	for pw, ok := range map[string]bool{
		"short-pass1":            false, // 11 characters
		"Password1234":           false, // common, case-insensitive
		"ana@example.com":        false, // the email
		"tangerine-orbit-74":     true,
		"ünïcödé-pässwörd":       true, // 16 runes
		strings.Repeat("x", 257): false,
	} {
		err := CheckPolicy(pw, "ana@example.com")
		if (err == nil) != ok || (err != nil && !errors.Is(err, ErrWeakPassword)) {
			t.Errorf("CheckPolicy(%q) = %v, want ok=%v", pw, err, ok)
		}
	}
}

func TestArgon2HashVerifyAndRehashOnParamChange(t *testing.T) {
	old := NewHasher(fast)
	h, err := old.Hash("tangerine-orbit-74")
	if err != nil || !strings.HasPrefix(h, "$argon2id$v=19$m=1024,t=1,p=1$") {
		t.Fatalf("hash %q err %v", h, err)
	}
	if ok, rehash, err := old.Verify("tangerine-orbit-74", h); !ok || rehash || err != nil {
		t.Fatalf("same params: ok=%v rehash=%v err=%v", ok, rehash, err)
	}
	if ok, _, _ := old.Verify("tangerine-orbit-75", h); ok {
		t.Fatal("wrong password accepted")
	}
	stronger := NewHasher(Params{Memory: 2048, Time: 2, Threads: 1})
	if ok, rehash, _ := stronger.Verify("tangerine-orbit-74", h); !ok || !rehash {
		t.Fatalf("changed params must still verify and ask for a rehash: ok=%v rehash=%v", ok, rehash)
	}
	if _, _, err := old.Verify("x", "$bcrypt$nope"); err == nil {
		t.Fatal("a foreign hash format must be an error")
	}
	if h2, _ := old.Hash("tangerine-orbit-74"); h2 == h {
		t.Fatal("two hashes of one password must differ (random salt)")
	}
}

func TestSetupLinkSingleUseAndExpiry(t *testing.T) {
	ctx := context.Background()
	st := db(t)
	now := time.Now()
	raw, err := NewSetupToken(ctx, st.W, now)
	if err != nil {
		t.Fatal(err)
	}
	consume := func(at time.Time) error {
		tx, _ := st.W.BeginTx(ctx, nil)
		defer tx.Rollback()
		_, err := ConsumeToken(ctx, tx, raw, "setup", at)
		if err == nil {
			tx.Commit()
		}
		return err
	}
	if !TokenUsable(ctx, st.R, raw, "setup", now) || TokenUsable(ctx, st.R, raw, "invite", now) {
		t.Fatal("usable only as a setup token")
	}
	if err := consume(now.Add(SetupTTL + time.Second)); !errors.Is(err, ErrTokenInvalid) {
		t.Fatalf("expired token: %v", err)
	}
	if err := consume(now.Add(time.Minute)); err != nil {
		t.Fatalf("first use: %v", err)
	}
	if err := consume(now.Add(2 * time.Minute)); !errors.Is(err, ErrTokenInvalid) {
		t.Fatalf("second use: %v", err)
	}
	var stored string
	st.R.QueryRow("SELECT token_hash FROM one_time_tokens").Scan(&stored)
	if stored == raw || stored != HashSecret(raw) {
		t.Fatal("only the hash may be stored")
	}
}

func TestNewSetupLinkInvalidatesOld(t *testing.T) {
	ctx := context.Background()
	st := db(t)
	first, _ := NewSetupToken(ctx, st.W, time.Now())
	second, _ := NewSetupToken(ctx, st.W, time.Now())
	if TokenUsable(ctx, st.R, first, "setup", time.Now()) || !TokenUsable(ctx, st.R, second, "setup", time.Now()) {
		t.Fatal("only the newest setup token may work")
	}
}

func TestIdleAndAbsoluteExpiryAndRevokeAll(t *testing.T) {
	ctx := context.Background()
	st := db(t)
	uid := addUser(t, st, "a@x.test")
	clock := time.Now()
	s := &Sessions{W: st.W, R: st.R, Now: func() time.Time { return clock }}
	raw, err := s.Create(ctx, uid)
	if err != nil {
		t.Fatal(err)
	}
	if _, ok, _ := s.Lookup(ctx, raw); !ok {
		t.Fatal("fresh session not found")
	}
	clock = clock.Add(IdleTimeout - time.Hour) // used just before the idle limit: still alive, and refreshed
	if _, ok, _ := s.Lookup(ctx, raw); !ok {
		t.Fatal("session died before the idle limit")
	}
	clock = clock.Add(IdleTimeout - time.Hour) // 27 days after login, but used within 14 days
	if _, ok, _ := s.Lookup(ctx, raw); !ok {
		t.Fatal("an active session died before the absolute limit")
	}
	clock = clock.Add(4 * 24 * time.Hour) // past 30 days since login
	if _, ok, _ := s.Lookup(ctx, raw); ok {
		t.Fatal("session outlived the absolute limit")
	}
	idle, _ := s.Create(ctx, uid)
	clock = clock.Add(IdleTimeout + time.Minute)
	if _, ok, _ := s.Lookup(ctx, idle); ok {
		t.Fatal("session outlived the idle limit")
	}
	a, _ := s.Create(ctx, uid)
	b, _ := s.Create(ctx, uid)
	if err := s.RevokeAll(ctx, uid); err != nil {
		t.Fatal(err)
	}
	for _, r := range []string{a, b} {
		if _, ok, _ := s.Lookup(ctx, r); ok {
			t.Fatal("RevokeAll left a session")
		}
	}
	other, _ := s.Create(ctx, uid)
	st.W.Exec("UPDATE users SET active=0 WHERE id=?", uid)
	if _, ok, _ := s.Lookup(ctx, other); ok {
		t.Fatal("a deactivated user's session still works")
	}
}

func TestAccountProgressiveDelay(t *testing.T) {
	clock := time.Now()
	th := NewThrottle(func() time.Time { return clock })
	for i := 0; i < 5; i++ {
		if ok, _ := th.Allow("ana", "1.1.1.1"); !ok {
			t.Fatalf("attempt %d blocked too early", i+1)
		}
		th.Fail("ana", "1.1.1.1")
	}
	if ok, wait := th.Allow("ana", "2.2.2.2"); ok || wait != time.Second {
		t.Fatalf("6th try from any IP must wait 1 s: ok=%v wait=%v", ok, wait)
	}
	clock = clock.Add(time.Second)
	th.Fail("ana", "3.3.3.3")
	if _, wait := th.Allow("ana", "3.3.3.3"); wait != 2*time.Second {
		t.Fatalf("next wait %v, want 2 s", wait)
	}
	for i := 0; i < 10; i++ {
		clock = clock.Add(time.Minute)
		th.Fail("ana", "4.4.4.4")
	}
	if _, wait := th.Allow("ana", "4.4.4.4"); wait != maxAccountGap {
		t.Fatalf("wait %v, want the 60 s cap", wait)
	}
	if ok, _ := th.Allow("ben", "4.4.4.4"); !ok {
		t.Fatal("another account from the same IP must not be delayed")
	}
	th.Succeed("ana")
	if ok, _ := th.Allow("ana", "4.4.4.4"); !ok {
		t.Fatal("success must clear the account's failures")
	}
	clock = clock.Add(window + time.Minute)
	th.Fail("cy", "9.9.9.9")
	if ok, _ := th.Allow("cy", "9.9.9.9"); !ok {
		t.Fatal("old failures must age out")
	}
}

func TestIPBlock(t *testing.T) {
	clock := time.Now()
	th := NewThrottle(func() time.Time { return clock })
	for i := 0; i < ipLimit; i++ {
		th.Fail("user"+string(rune('a'+i)), "6.6.6.6")
	}
	if ok, wait := th.Allow("fresh", "6.6.6.6"); ok || wait != window {
		t.Fatalf("IP must be blocked for 15 min: ok=%v wait=%v", ok, wait)
	}
	if ok, _ := th.Allow("fresh", "7.7.7.7"); !ok {
		t.Fatal("other IPs must not be blocked")
	}
	clock = clock.Add(window)
	if ok, _ := th.Allow("fresh", "6.6.6.6"); !ok {
		t.Fatal("block must end after 15 min")
	}
}

func TestClientIPTrustsOnlyConfiguredProxies(t *testing.T) {
	_, proxy, _ := net.ParseCIDR("10.0.0.0/8")
	r := httptest.NewRequest("GET", "/", nil)
	r.RemoteAddr = "203.0.113.9:5000"
	r.Header.Set("X-Forwarded-For", "1.2.3.4")
	if got := ClientIP(r, []*net.IPNet{proxy}); got != "203.0.113.9" {
		t.Fatalf("untrusted peer: %s", got)
	}
	r.RemoteAddr = "10.0.0.2:5000"
	r.Header.Set("X-Forwarded-For", "6.6.6.6, 198.51.100.7, 10.0.0.5")
	if got := ClientIP(r, []*net.IPNet{proxy}); got != "198.51.100.7" {
		t.Fatalf("via proxy: %s, want the right-most untrusted hop", got)
	}
}

func TestSameOriginAndCSRF(t *testing.T) {
	base, _ := url.Parse("https://rsi.example.com")
	r := httptest.NewRequest("POST", "/login", nil)
	if SameOrigin(r, base) {
		t.Fatal("a missing Origin must be refused")
	}
	r.Header.Set("Origin", "https://evil.example")
	if SameOrigin(r, base) {
		t.Fatal("a foreign Origin must be refused")
	}
	r.Header.Set("Origin", "https://rsi.example.com")
	if !SameOrigin(r, base) {
		t.Fatal("the own origin must pass")
	}
	sess := Session{CSRF: "tok"}
	r = httptest.NewRequest("POST", "/x", strings.NewReader("csrf=tok"))
	r.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	if !ValidCSRF(r, sess) {
		t.Fatal("the form token must pass")
	}
	r = httptest.NewRequest("POST", "/x", nil)
	r.Header.Set("X-CSRF-Token", "nope")
	if ValidCSRF(r, sess) || ValidCSRF(httptest.NewRequest("POST", "/x", nil), sess) {
		t.Fatal("a wrong or missing token must fail")
	}
}
