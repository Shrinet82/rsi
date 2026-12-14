// Package brain is the server's client for the Python brain (product_design.md section 8).
package brain

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// Contract must equal the brain's CONTRACT.
const Contract = 1

// Area and Row are the corpus the server pushes.
type Area struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Description string `json:"description"`
}

type Row struct {
	TicketID  int64   `json:"ticket_id"`
	Text      string  `json:"text"`
	AreaID    int64   `json:"area_id"`
	Priority  string  `json:"priority"`
	LLMAreaID *int64  `json:"llm_area_id"`
	LLMPrio   *string `json:"llm_priority"`
	FirstAt   string  `json:"first_at"`
	JudgedIn  *int64  `json:"judged_in"`
}

type Corpus struct {
	DBID          string `json:"db_id"`
	CorpusVersion int64  `json:"corpus_version"`
	Areas         []Area `json:"areas"`
	Rows          []Row  `json:"rows"`
}

// SuggestRequest asks for one ticket's suggestion.
type SuggestRequest struct {
	DBID           string  `json:"db_id"`
	CorpusVersion  int64   `json:"corpus_version"`
	DeadlineMS     int64   `json:"deadline_ms"`
	TicketID       int64   `json:"ticket_id"`
	Text           string  `json:"text"`
	PromptEditable string  `json:"prompt_editable"`
	TauArea        float64 `json:"tau_area"`
	TauPriority    float64 `json:"tau_priority"`
}

type Usage struct {
	Model        string  `json:"model"`
	InputTokens  int64   `json:"input_tokens"`
	OutputTokens int64   `json:"output_tokens"`
	CostUSD      float64 `json:"cost_usd"`
}

type Suggestion struct {
	NeedsHuman bool `json:"needs_human"`
	LLM        struct {
		AreaID   *int64  `json:"area_id"`
		Priority *string `json:"priority"`
	} `json:"llm"`
	Learner *struct {
		AreaID    *int64  `json:"area_id"`
		PArea     float64 `json:"p_area"`
		Priority  string  `json:"priority"`
		PPriority float64 `json:"p_priority"`
	} `json:"learner"`
	Final struct {
		AreaID          *int64  `json:"area_id"`
		Priority        *string `json:"priority"`
		LearnerArea     bool    `json:"learner_area"`
		LearnerPriority bool    `json:"learner_priority"`
	} `json:"final"`
	Usage []Usage `json:"usage"`
}

// Tau is one pair of learner trust thresholds.
type Tau struct {
	Area     float64 `json:"tau_area"`
	Priority float64 `json:"tau_priority"`
}

type ImproveRequest struct {
	DBID          string `json:"db_id"`
	CorpusVersion int64  `json:"corpus_version"`
	Current       Tau    `json:"current"`
	Seed          int64  `json:"seed"`
	Now           string `json:"now,omitempty"`
	MinFresh      int    `json:"min_fresh,omitempty"`
}

type ImproveResult struct {
	Status     string   `json:"status"` // promoted, rejected, no_candidate, not_ready
	Reason     string   `json:"reason"`
	Candidate  Tau      `json:"candidate"`
	RankIDs    []int64  `json:"rank_ids"`
	JudgeIDs   []int64  `json:"judge_ids"`
	GainPoints *float64 `json:"gain_points"`
	P          *float64 `json:"p"`
	MDEPoints  *float64 `json:"mde_points"`
}

// Error is a contract error from the brain, or Unreachable when there was no answer.
type Error struct {
	Status      int     // 0 when unreachable
	Code        string  // corpus_needed, throttled, credentials, config, contract_mismatch, bad_*, unauthorized, unreachable
	RetryAfterS int     `json:"retry_after_s"`
	Usage       []Usage `json:"usage"`
	Detail      string  `json:"detail"`
}

func (e *Error) Error() string { return fmt.Sprintf("brain: %d %s %s", e.Status, e.Code, e.Detail) }

// Class tells the job worker what to do with an error (the table in section 8).
type Class int

const (
	PushCorpus  Class = iota // push the corpus and retry at once
	Transient                // back off; does not count an attempt
	PauseGlobal              // pause the triage lane with a banner; does not count
	Fatal                    // fail the job now
	Counted                  // back off; counts an attempt
)

// Classify maps an error to the worker's action.
func Classify(err error) Class {
	var e *Error
	if !errors.As(err, &e) {
		return Counted
	}
	switch e.Code {
	case "corpus_needed":
		return PushCorpus
	case "throttled", "unreachable":
		return Transient
	case "credentials", "contract_mismatch", "unauthorized":
		return PauseGlobal
	case "config", "bad_corpus", "bad_request", "bad_prompt":
		return Fatal
	default:
		return Counted
	}
}

// Client talks to one brain.
type Client struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

// New returns a client with a 60 s ceiling per call (requests also carry their own deadline).
func New(baseURL, token string) *Client {
	return &Client{BaseURL: strings.TrimRight(baseURL, "/"), Token: token, HTTP: &http.Client{Timeout: 60 * time.Second}}
}

func (c *Client) PushCorpus(ctx context.Context, corpus Corpus) error {
	return c.post(ctx, "/v1/corpus", corpus, nil)
}

func (c *Client) Suggest(ctx context.Context, req SuggestRequest) (Suggestion, error) {
	var s Suggestion
	return s, c.post(ctx, "/v1/suggest", req, &s)
}

func (c *Client) Improve(ctx context.Context, req ImproveRequest) (ImproveResult, error) {
	var r ImproveResult
	return r, c.post(ctx, "/v1/improve", req, &r)
}

// Health returns the brain's loaded corpus version (nil when none).
func (c *Client) Health(ctx context.Context) (*int64, error) {
	var h struct {
		Contract      int    `json:"contract"`
		CorpusVersion *int64 `json:"corpus_version"`
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.BaseURL+"/v1/health", nil)
	if err != nil {
		return nil, err
	}
	if err := c.do(req, &h); err != nil {
		return nil, err
	}
	if h.Contract != Contract {
		return nil, &Error{Status: 426, Code: "contract_mismatch", Detail: fmt.Sprintf("brain contract %d", h.Contract)}
	}
	return h.CorpusVersion, nil
}

func (c *Client) post(ctx context.Context, path string, body, out any) error {
	fields := map[string]any{}
	if b, err := json.Marshal(body); err != nil {
		return err
	} else if err := json.Unmarshal(b, &fields); err != nil {
		return err
	}
	fields["contract"] = Contract
	b, err := json.Marshal(fields)
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.BaseURL+path, bytes.NewReader(b))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+c.Token)
	return c.do(req, out)
}

func (c *Client) do(req *http.Request, out any) error {
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return &Error{Code: "unreachable", Detail: err.Error()}
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return &Error{Status: resp.StatusCode, Code: "unreachable", Detail: err.Error()}
	}
	if resp.StatusCode != http.StatusOK {
		e := &Error{Status: resp.StatusCode}
		var body struct {
			Error       string  `json:"error"`
			RetryAfterS int     `json:"retry_after_s"`
			Usage       []Usage `json:"usage"`
			Detail      any     `json:"detail"`
		}
		if json.Unmarshal(raw, &body) == nil && body.Error != "" {
			e.Code, e.RetryAfterS, e.Usage = body.Error, body.RetryAfterS, body.Usage
			if body.Detail != nil {
				e.Detail = fmt.Sprint(body.Detail)
			}
		} else {
			e.Code = "unexpected"
		}
		return e
	}
	if out == nil {
		return nil
	}
	return json.Unmarshal(raw, out)
}
