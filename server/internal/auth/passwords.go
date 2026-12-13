// Package auth holds password hashing, one-time tokens, sessions, CSRF checks and login throttling
// (product_design.md section 10).
package auth

import (
	"bufio"
	"crypto/rand"
	"crypto/subtle"
	_ "embed"
	"encoding/base64"
	"errors"
	"fmt"
	"strings"
	"unicode/utf8"

	"golang.org/x/crypto/argon2"
)

// Params are argon2id cost parameters.
type Params struct {
	Memory  uint32 // KiB
	Time    uint32
	Threads uint8
}

// DefaultParams: 64 MiB, one pass, four lanes.
var DefaultParams = Params{Memory: 64 * 1024, Time: 1, Threads: 4}

const (
	saltLen   = 16
	keyLen    = 32
	minLength = 12
	maxLength = 256
)

// ErrWeakPassword wraps every password-policy failure.
var ErrWeakPassword = errors.New("weak password")

//go:embed common-passwords.txt
var commonList string

var common = func() map[string]bool {
	m := map[string]bool{}
	sc := bufio.NewScanner(strings.NewReader(commonList))
	for sc.Scan() {
		if w := strings.TrimSpace(sc.Text()); w != "" && !strings.HasPrefix(w, "#") {
			m[strings.ToLower(w)] = true
		}
	}
	return m
}()

// CheckPolicy enforces the length bounds, the common-password list and "not your email".
func CheckPolicy(password, email string) error {
	n := utf8.RuneCountInString(password)
	switch {
	case n < minLength:
		return fmt.Errorf("%w: use at least %d characters", ErrWeakPassword, minLength)
	case n > maxLength:
		return fmt.Errorf("%w: use at most %d characters", ErrWeakPassword, maxLength)
	case common[strings.ToLower(password)]:
		return fmt.Errorf("%w: this password is too common", ErrWeakPassword)
	case strings.EqualFold(password, email):
		return fmt.Errorf("%w: do not use your email address", ErrWeakPassword)
	}
	return nil
}

// Hasher hashes with fixed parameters; at most two hashes run at once, bounding memory to 2 x Params.Memory.
type Hasher struct {
	P   Params
	sem chan struct{}
}

// NewHasher returns a Hasher for p.
func NewHasher(p Params) *Hasher { return &Hasher{P: p, sem: make(chan struct{}, 2)} }

func (h *Hasher) key(password string, salt []byte, p Params) []byte {
	h.sem <- struct{}{}
	defer func() { <-h.sem }()
	return argon2.IDKey([]byte(password), salt, p.Time, p.Memory, p.Threads, keyLen)
}

// Hash returns the PHC string: $argon2id$v=19$m=...,t=...,p=...$salt$key.
func (h *Hasher) Hash(password string) (string, error) {
	salt := make([]byte, saltLen)
	if _, err := rand.Read(salt); err != nil {
		return "", err
	}
	k := h.key(password, salt, h.P)
	b64 := base64.RawStdEncoding
	return fmt.Sprintf("$argon2id$v=%d$m=%d,t=%d,p=%d$%s$%s",
		argon2.Version, h.P.Memory, h.P.Time, h.P.Threads, b64.EncodeToString(salt), b64.EncodeToString(k)), nil
}

// Verify reports whether password matches encoded, and whether the hash should be redone with the current parameters.
func (h *Hasher) Verify(password, encoded string) (ok, rehash bool, err error) {
	p, salt, want, err := decode(encoded)
	if err != nil {
		return false, false, err
	}
	got := h.key(password, salt, p)
	if subtle.ConstantTimeCompare(got, want) != 1 {
		return false, false, nil
	}
	return true, p != h.P || len(want) != keyLen, nil
}

func decode(encoded string) (Params, []byte, []byte, error) {
	parts := strings.Split(encoded, "$")
	if len(parts) != 6 || parts[1] != "argon2id" {
		return Params{}, nil, nil, errors.New("not an argon2id hash")
	}
	var v int
	var p Params
	if _, err := fmt.Sscanf(parts[2], "v=%d", &v); err != nil || v != argon2.Version {
		return Params{}, nil, nil, errors.New("unsupported argon2 version")
	}
	if _, err := fmt.Sscanf(parts[3], "m=%d,t=%d,p=%d", &p.Memory, &p.Time, &p.Threads); err != nil {
		return Params{}, nil, nil, errors.New("bad argon2 parameters")
	}
	b64 := base64.RawStdEncoding
	salt, err1 := b64.DecodeString(parts[4])
	key, err2 := b64.DecodeString(parts[5])
	if err1 != nil || err2 != nil || len(salt) == 0 || len(key) == 0 {
		return Params{}, nil, nil, errors.New("bad argon2 encoding")
	}
	return p, salt, key, nil
}

// dummyHash is verified against when an email is unknown, so timing does not reveal which accounts exist.
func (h *Hasher) dummyHash() string {
	return fmt.Sprintf("$argon2id$v=%d$m=%d,t=%d,p=%d$%s$%s", argon2.Version, h.P.Memory, h.P.Time, h.P.Threads,
		"AAAAAAAAAAAAAAAAAAAAAA", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
}

// VerifyUnknown burns the same work as a real verification and always fails.
func (h *Hasher) VerifyUnknown(password string) {
	_, _, _ = h.Verify(password, h.dummyHash())
}
