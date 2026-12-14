// Package config reads the server's settings from the environment and validates them at startup
// (product_design.md section 11).
package config

import (
	"fmt"
	"log/slog"
	"net"
	"net/url"
	"strconv"
	"strings"
)

// Config holds the validated server settings.
type Config struct {
	BaseURL        *url.URL     // RSI_BASE_URL: absolute http(s) URL, no path
	Listen         string       // RSI_LISTEN, default ":8080"
	DataDir        string       // RSI_DATA_DIR, default "/data"
	TrustedProxies []*net.IPNet // RSI_TRUSTED_PROXIES, comma-separated CIDRs, default none
	LogLevel       slog.Level   // RSI_LOG_LEVEL, default info
	BrainURL       string       // RSI_BRAIN_URL, default http://rsi-brain:8000
	BrainToken     string       // RSI_BRAIN_TOKEN; empty disables triage (the pages say so)
	GateMinFresh   int          // RSI_GATE_MIN_FRESH, default 100: reviews needed before the first improve attempt
}

// Load reads the settings through getenv (os.Getenv in production) and reports every problem at once.
func Load(getenv func(string) string) (Config, error) {
	var c Config
	var problems []string

	raw := strings.TrimSpace(getenv("RSI_BASE_URL"))
	switch u, err := url.Parse(raw); {
	case raw == "":
		problems = append(problems, "RSI_BASE_URL is required (for example http://localhost:8080)")
	case err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "":
		problems = append(problems, fmt.Sprintf("RSI_BASE_URL %q must be an absolute http(s) URL", raw))
	case (u.Path != "" && u.Path != "/") || u.RawQuery != "" || u.Fragment != "":
		problems = append(problems, fmt.Sprintf("RSI_BASE_URL %q must not have a path, query or fragment", raw))
	default:
		u.Path = ""
		c.BaseURL = u
	}

	c.Listen = orDefault(getenv("RSI_LISTEN"), ":8080")
	if _, _, err := net.SplitHostPort(c.Listen); err != nil {
		problems = append(problems, fmt.Sprintf("RSI_LISTEN %q must be host:port", c.Listen))
	}
	c.DataDir = orDefault(getenv("RSI_DATA_DIR"), "/data")

	for _, s := range strings.Split(getenv("RSI_TRUSTED_PROXIES"), ",") {
		if s = strings.TrimSpace(s); s == "" {
			continue
		}
		_, n, err := net.ParseCIDR(s)
		if err != nil {
			problems = append(problems, fmt.Sprintf("RSI_TRUSTED_PROXIES entry %q is not a CIDR", s))
			continue
		}
		c.TrustedProxies = append(c.TrustedProxies, n)
	}

	if err := c.LogLevel.UnmarshalText([]byte(orDefault(getenv("RSI_LOG_LEVEL"), "info"))); err != nil {
		problems = append(problems, "RSI_LOG_LEVEL must be debug, info, warn or error")
	}

	c.BrainURL = strings.TrimRight(orDefault(getenv("RSI_BRAIN_URL"), "http://rsi-brain:8000"), "/")
	if u, err := url.Parse(c.BrainURL); err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		problems = append(problems, fmt.Sprintf("RSI_BRAIN_URL %q must be an http(s) URL", c.BrainURL))
	}
	c.BrainToken = strings.TrimSpace(getenv("RSI_BRAIN_TOKEN"))
	if c.BrainToken != "" && len(c.BrainToken) < 32 {
		problems = append(problems, "RSI_BRAIN_TOKEN must be at least 32 characters (openssl rand -hex 32)")
	}
	c.GateMinFresh = 100
	if v := strings.TrimSpace(getenv("RSI_GATE_MIN_FRESH")); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 20 {
			problems = append(problems, "RSI_GATE_MIN_FRESH must be a whole number of at least 20")
		}
		c.GateMinFresh = n
	}

	if len(problems) > 0 {
		return Config{}, fmt.Errorf("invalid configuration:\n  %s", strings.Join(problems, "\n  "))
	}
	return c, nil
}

// SecureCookies is true exactly when the public URL is https (not by inspecting requests, which fails behind a proxy).
func (c Config) SecureCookies() bool { return c.BaseURL.Scheme == "https" }

func orDefault(v, d string) string {
	if v = strings.TrimSpace(v); v == "" {
		return d
	}
	return v
}
