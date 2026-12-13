package auth

import (
	"crypto/subtle"
	"net/http"
	"net/url"
)

// CSRFField is the form field (and X-CSRF-Token the header) carrying the session's CSRF token.
const CSRFField = "csrf"

// ValidCSRF reports whether a state-changing request carries the session's token.
func ValidCSRF(r *http.Request, sess Session) bool {
	got := r.Header.Get("X-CSRF-Token")
	if got == "" {
		got = r.PostFormValue(CSRFField)
	}
	return got != "" && subtle.ConstantTimeCompare([]byte(got), []byte(sess.CSRF)) == 1
}

// SameOrigin reports whether a pre-session POST (login, setup, invite, reset) comes from base's own origin.
// Browsers send Origin on every cross-site POST; a missing Origin is refused too.
func SameOrigin(r *http.Request, base *url.URL) bool {
	o := r.Header.Get("Origin")
	return o != "" && o == base.Scheme+"://"+base.Host
}
