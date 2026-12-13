package brain

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
)

// fake serves canned brain answers and records what it was sent.
func fake(t *testing.T, status int, body string) (*Client, *map[string]any) {
	t.Helper()
	got := map[string]any{}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer tok" {
			t.Errorf("missing bearer token")
		}
		_ = json.NewDecoder(r.Body).Decode(&got)
		w.WriteHeader(status)
		fmt.Fprint(w, body)
	}))
	t.Cleanup(srv.Close)
	return New(srv.URL, "tok"), &got
}

func TestRequestsCarryTheContractAndDecodeSuggestions(t *testing.T) {
	c, sent := fake(t, 200, `{"contract":1,"needs_human":false,"llm":{"area_id":3,"priority":"P2"},
		"learner":{"area_id":3,"p_area":0.7,"priority":"P1","p_priority":0.9},
		"final":{"area_id":3,"priority":"P1","learner_area":false,"learner_priority":true},
		"usage":[{"model":"m","input_tokens":800,"output_tokens":20,"cost_usd":0.00005}]}`)
	s, err := c.Suggest(context.Background(), SuggestRequest{DBID: "d", CorpusVersion: 4, TicketID: 9, Text: "x", TauArea: 1.01, TauPriority: 0.65})
	if err != nil {
		t.Fatal(err)
	}
	if (*sent)["contract"] != float64(Contract) || (*sent)["corpus_version"] != float64(4) {
		t.Fatalf("sent %v", *sent)
	}
	if *s.Final.Priority != "P1" || !s.Final.LearnerPriority || s.Learner.PPriority != 0.9 || len(s.Usage) != 1 {
		t.Fatalf("decoded %+v", s)
	}
}

func TestErrorTableClassification(t *testing.T) {
	cases := []struct {
		status int
		body   string
		class  Class
		retry  int
	}{
		{409, `{"error":"corpus_needed"}`, PushCorpus, 0},
		{429, `{"error":"throttled","retry_after_s":42}`, Transient, 42},
		{503, `{"error":"credentials"}`, PauseGlobal, 0},
		{426, `{"error":"contract_mismatch"}`, PauseGlobal, 0},
		{422, `{"error":"config","usage":[{"model":"m","cost_usd":0.001}]}`, Fatal, 0},
		{500, `oops`, Counted, 0},
	}
	for _, tc := range cases {
		c, _ := fake(t, tc.status, tc.body)
		_, err := c.Suggest(context.Background(), SuggestRequest{})
		var e *Error
		if !errors.As(err, &e) || e.Status != tc.status || Classify(err) != tc.class || e.RetryAfterS != tc.retry {
			t.Errorf("%d %s: err %v class %v", tc.status, tc.body, err, Classify(err))
		}
	}
	unreachable := New("http://127.0.0.1:1", "tok")
	if _, err := unreachable.Suggest(context.Background(), SuggestRequest{}); Classify(err) != Transient {
		t.Errorf("an unreachable brain must be transient: %v", err)
	}
}

// TestBrainContract runs against a real brain (the rsi-brain image with RSI_BRAIN_PROVIDER=fake) when
// RSI_BRAIN_TEST_URL and RSI_BRAIN_TEST_TOKEN are set; CI starts one. It checks corpus, suggest, improve and 409.
func TestBrainContract(t *testing.T) {
	url, token := os.Getenv("RSI_BRAIN_TEST_URL"), os.Getenv("RSI_BRAIN_TEST_TOKEN")
	if url == "" {
		t.Skip("RSI_BRAIN_TEST_URL not set")
	}
	ctx := context.Background()
	c := New(url, token)
	if _, err := c.Health(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Suggest(ctx, SuggestRequest{DBID: "contract-test", CorpusVersion: 999, Text: "x", TauArea: 1.01, TauPriority: 1.01}); Classify(err) != PushCorpus {
		t.Fatalf("an unknown corpus must ask for a push: %v", err)
	}
	var rows []Row
	llm, prio := int64(0), "P2"
	for i := int64(0); i < 200; i++ {
		billing := i%2 == 0
		area, truth, text := int64(2), "P3", fmt.Sprintf("button %d css misaligned page", i)
		if billing {
			area, truth, text = 1, "P1", fmt.Sprintf("refund %d card charged twice invoice", i)
		}
		llm = area
		a, p := llm, prio
		rows = append(rows, Row{TicketID: i, Text: text, AreaID: area, Priority: truth, LLMAreaID: &a, LLMPrio: &p, FirstAt: "2027-01-01T00:00:00"})
	}
	corpus := Corpus{DBID: "contract-test", CorpusVersion: 1, Areas: []Area{{1, "billing", "payments"}, {2, "frontend", "pages"}}, Rows: rows}
	if err := c.PushCorpus(ctx, corpus); err != nil {
		t.Fatal(err)
	}
	s, err := c.Suggest(ctx, SuggestRequest{DBID: "contract-test", CorpusVersion: 1, DeadlineMS: 50000, TicketID: 500,
		Text: "refund please, card charged twice", TauArea: 1.01, TauPriority: 1.01})
	if err != nil || s.Final.AreaID == nil || *s.Final.AreaID != 1 || s.Learner == nil || s.Learner.Priority != "P1" {
		t.Fatalf("suggest: %+v %v", s, err)
	}
	r, err := c.Improve(ctx, ImproveRequest{DBID: "contract-test", CorpusVersion: 1, Current: Tau{1.01, 1.01}, Seed: 3, Now: "2027-06-01T00:00:00"})
	if err != nil || r.Status != "promoted" || len(r.JudgeIDs) != 120 || r.Candidate.Priority > 1.0 {
		t.Fatalf("improve: %+v %v", r, err)
	}
}
