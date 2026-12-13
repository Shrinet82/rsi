package auth

import (
	"net"
	"net/http"
	"strings"
	"sync"
	"time"
)

// Throttle limits failed logins in memory (single process; it resets on restart, as documented):
// per account, after 5 failures in 15 minutes each further try waits 1, 2, 4 ... up to 60 seconds after the last failure;
// per client IP, 20 failures in 15 minutes block that IP for 15 minutes.
type Throttle struct {
	mu       sync.Mutex
	Now      func() time.Time
	accounts map[string][]time.Time
	ips      map[string][]time.Time
	blocked  map[string]time.Time
}

const (
	window        = 15 * time.Minute
	accountFree   = 5
	ipLimit       = 20
	maxAccountGap = 60 * time.Second
)

// NewThrottle returns an empty throttle.
func NewThrottle(now func() time.Time) *Throttle {
	return &Throttle{Now: now, accounts: map[string][]time.Time{}, ips: map[string][]time.Time{}, blocked: map[string]time.Time{}}
}

// Allow reports whether a login attempt may run now, and if not, how long to wait.
func (t *Throttle) Allow(account, ip string) (bool, time.Duration) {
	t.mu.Lock()
	defer t.mu.Unlock()
	now := t.Now()
	if until, ok := t.blocked[ip]; ok {
		if now.Before(until) {
			return false, until.Sub(now)
		}
		delete(t.blocked, ip)
	}
	fails := recent(t.accounts[account], now)
	t.accounts[account] = fails
	if n := len(fails); n >= accountFree {
		gap := time.Second << min(n-accountFree, 6)
		gap = min(gap, maxAccountGap)
		if wait := fails[n-1].Add(gap).Sub(now); wait > 0 {
			return false, wait
		}
	}
	return true, 0
}

// Fail records a failed attempt.
func (t *Throttle) Fail(account, ip string) {
	t.mu.Lock()
	defer t.mu.Unlock()
	now := t.Now()
	t.accounts[account] = append(recent(t.accounts[account], now), now)
	t.ips[ip] = append(recent(t.ips[ip], now), now)
	if len(t.ips[ip]) >= ipLimit {
		t.blocked[ip] = now.Add(window)
		delete(t.ips, ip)
	}
}

// Succeed clears the account's failures.
func (t *Throttle) Succeed(account string) {
	t.mu.Lock()
	defer t.mu.Unlock()
	delete(t.accounts, account)
}

func recent(ts []time.Time, now time.Time) []time.Time {
	i := 0
	for i < len(ts) && now.Sub(ts[i]) > window {
		i++
	}
	return ts[i:]
}

// ClientIP is the socket address, or, when that address is a trusted proxy, the right-most X-Forwarded-For entry
// that is not itself a trusted proxy.
func ClientIP(r *http.Request, trusted []*net.IPNet) string {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		host = r.RemoteAddr
	}
	if !isTrusted(host, trusted) {
		return host
	}
	hops := strings.Split(r.Header.Get("X-Forwarded-For"), ",")
	for i := len(hops) - 1; i >= 0; i-- {
		h := strings.TrimSpace(hops[i])
		if h != "" && !isTrusted(h, trusted) {
			return h
		}
	}
	return host
}

func isTrusted(addr string, trusted []*net.IPNet) bool {
	ip := net.ParseIP(addr)
	if ip == nil {
		return false
	}
	for _, n := range trusted {
		if n.Contains(ip) {
			return true
		}
	}
	return false
}
