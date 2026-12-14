package config

import (
	"log/slog"
	"strings"
	"testing"
)

func env(m map[string]string) func(string) string { return func(k string) string { return m[k] } }

func TestConfigRejectsMissingBaseURL(t *testing.T) {
	_, err := Load(env(nil))
	if err == nil || !strings.Contains(err.Error(), "RSI_BASE_URL is required") {
		t.Fatalf("want a missing RSI_BASE_URL error, got %v", err)
	}
}

func TestConfigRejectsBadValuesAllAtOnce(t *testing.T) {
	_, err := Load(env(map[string]string{
		"RSI_BASE_URL": "http://x.test/app", "RSI_LISTEN": "8080", "RSI_TRUSTED_PROXIES": "10.0.0.0/8, nope", "RSI_LOG_LEVEL": "loud",
	}))
	if err == nil {
		t.Fatal("want an error")
	}
	for _, want := range []string{"must not have a path", "RSI_LISTEN", `"nope" is not a CIDR`, "RSI_LOG_LEVEL"} {
		if !strings.Contains(err.Error(), want) {
			t.Errorf("error %q lacks %q", err, want)
		}
	}
	for _, bad := range []string{"localhost:8080", "ftp://x.test", "https://"} {
		if _, err := Load(env(map[string]string{"RSI_BASE_URL": bad})); err == nil {
			t.Errorf("RSI_BASE_URL %q accepted", bad)
		}
	}
}

func TestConfigDefaultsAndSecureCookies(t *testing.T) {
	c, err := Load(env(map[string]string{"RSI_BASE_URL": "https://rsi.example.com/"}))
	if err != nil {
		t.Fatal(err)
	}
	if c.Listen != ":8080" || c.DataDir != "/data" || c.LogLevel != slog.LevelInfo || len(c.TrustedProxies) != 0 {
		t.Errorf("unexpected defaults: %+v", c)
	}
	if c.BaseURL.String() != "https://rsi.example.com" || !c.SecureCookies() {
		t.Errorf("base URL %s, secure %v", c.BaseURL, c.SecureCookies())
	}
	c, _ = Load(env(map[string]string{"RSI_BASE_URL": "http://localhost:8080"}))
	if c.SecureCookies() {
		t.Error("http base URL must not set Secure cookies")
	}
}

func TestBrainAndGateSettings(t *testing.T) {
	c, err := Load(env(map[string]string{"RSI_BASE_URL": "http://x.test"}))
	if err != nil || c.BrainURL != "http://rsi-brain:8000" || c.BrainToken != "" || c.GateMinFresh != 100 {
		t.Fatalf("defaults %+v %v", c, err)
	}
	_, err = Load(env(map[string]string{"RSI_BASE_URL": "http://x.test", "RSI_BRAIN_TOKEN": "short", "RSI_GATE_MIN_FRESH": "5", "RSI_BRAIN_URL": "rsi-brain"}))
	for _, want := range []string{"RSI_BRAIN_TOKEN", "RSI_GATE_MIN_FRESH", "RSI_BRAIN_URL"} {
		if err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("want a %s error, got %v", want, err)
		}
	}
}
