package learning

import (
	"context"
	"database/sql"
	"strconv"

	"github.com/Shrinet82/rsi/server/internal/brain"
)

// Corpus reads what the brain needs, in one read transaction so the version and the rows match.
func (s *Service) Corpus(ctx context.Context) (brain.Corpus, error) {
	var c brain.Corpus
	tx, err := s.R.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return c, err
	}
	defer tx.Rollback() //nolint:errcheck // read-only
	var version string
	if err := tx.QueryRowContext(ctx, "SELECT value FROM meta WHERE key='db_id'").Scan(&c.DBID); err != nil {
		return c, err
	}
	if err := tx.QueryRowContext(ctx, "SELECT value FROM meta WHERE key='corpus_version'").Scan(&version); err != nil {
		return c, err
	}
	c.CorpusVersion, _ = strconv.ParseInt(version, 10, 64)
	rows, err := tx.QueryContext(ctx, "SELECT id, name, description FROM areas WHERE archived=0 ORDER BY id")
	if err != nil {
		return c, err
	}
	for rows.Next() {
		var a brain.Area
		if err := rows.Scan(&a.ID, &a.Name, &a.Description); err != nil {
			rows.Close()
			return c, err
		}
		c.Areas = append(c.Areas, a)
	}
	rows.Close()
	rows, err = tx.QueryContext(ctx, "SELECT c.ticket_id, c.text, c.area_id, c.priority, s.llm_area_id, s.llm_priority, c.first_at, c.judged_in "+
		"FROM corrections c JOIN suggestions s ON s.id=c.suggestion_id JOIN areas a ON a.id=c.area_id WHERE a.archived=0 ORDER BY c.ticket_id")
	if err != nil {
		return c, err
	}
	defer rows.Close()
	c.Rows = []brain.Row{}
	for rows.Next() {
		var r brain.Row
		var llmArea, judged sql.NullInt64
		var llmPrio sql.NullString
		if err := rows.Scan(&r.TicketID, &r.Text, &r.AreaID, &r.Priority, &llmArea, &llmPrio, &r.FirstAt, &judged); err != nil {
			return c, err
		}
		if llmArea.Valid {
			r.LLMAreaID = &llmArea.Int64
		}
		if llmPrio.Valid {
			r.LLMPrio = &llmPrio.String
		}
		if judged.Valid {
			r.JudgedIn = &judged.Int64
		}
		c.Rows = append(c.Rows, r)
	}
	return c, rows.Err()
}

// pushCorpus sends the current corpus to the brain.
func (s *Service) pushCorpus(ctx context.Context) (brain.Corpus, error) {
	c, err := s.Corpus(ctx)
	if err != nil {
		return c, err
	}
	return c, s.Brain.PushCorpus(ctx, c)
}
