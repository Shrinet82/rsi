package tickets

import (
	"context"
	"database/sql"
	"errors"
	"testing"

	"github.com/Shrinet82/rsi/server/internal/store"
)

var ctx = context.Background()

func setup(t *testing.T) (*Service, int64, int64) {
	t.Helper()
	st, err := store.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	if _, err := st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	var ana, ben int64
	st.W.QueryRow("INSERT INTO users (email, name, role, created_at) VALUES ('ana@x.test', 'Ana', 'admin', ?) RETURNING id", store.Now()).Scan(&ana)
	st.W.QueryRow("INSERT INTO users (email, name, role, created_at) VALUES ('ben@x.test', 'Ben', 'member', ?) RETURNING id", store.Now()).Scan(&ben)
	return New(st), ana, ben
}

func some(v int64) sql.NullInt64   { return sql.NullInt64{Int64: v, Valid: true} }
func prio(p string) sql.NullString { return sql.NullString{String: p, Valid: true} }

func field(err error) string {
	var v *ValidationError
	if errors.As(err, &v) {
		return v.Field
	}
	return ""
}

func TestCreateValidatesAndUsesTheAreaDefaultAssignee(t *testing.T) {
	s, ana, ben := setup(t)
	area, err := s.SaveArea(ctx, 0, "Billing", "payments", some(ben), false)
	if err != nil {
		t.Fatal(err)
	}
	for _, c := range []struct {
		f    Fields
		want string
	}{
		{Fields{Title: "   "}, "title"},
		{Fields{Title: "x", Priority: prio("P9")}, "priority"},
		{Fields{Title: "x", AreaID: some(999)}, "area"},
		{Fields{Title: "x", AssigneeID: some(999)}, "assignee"},
	} {
		if _, err := s.Create(ctx, ana, c.f); field(err) != c.want {
			t.Errorf("%+v: got %v, want a %s error", c.f, err, c.want)
		}
	}
	id, err := s.Create(ctx, ana, Fields{Title: "  Refund failed  ", Body: "Card charged twice.\n\n", AreaID: some(area), Priority: prio("P1")})
	if err != nil {
		t.Fatal(err)
	}
	tk, _ := s.Get(ctx, id)
	if tk.Title != "Refund failed" || tk.Body != "Card charged twice." || tk.Status != "open" || tk.AssigneeName.String != "Ben" ||
		tk.ReporterName != "Ana" || tk.Key() != "RSI-1" {
		t.Fatalf("created %+v", tk)
	}
}

func TestUpdateChecksTheVersionAndLogsEachChange(t *testing.T) {
	s, ana, ben := setup(t)
	id, _ := s.Create(ctx, ana, Fields{Title: "Login slow", Body: "b"})
	f := Fields{Title: "Login slow on Safari", Body: "b2", Status: "in_progress", Priority: prio("P2"), AssigneeID: some(ben)}
	if err := s.Update(ctx, ben, id, 1, f); err != nil {
		t.Fatal(err)
	}
	if err := s.Update(ctx, ana, id, 1, Fields{Title: "stale edit"}); !errors.Is(err, ErrConflict) {
		t.Fatalf("a stale version must conflict: %v", err)
	}
	tk, _ := s.Get(ctx, id)
	if tk.Version != 2 || tk.Title != "Login slow on Safari" {
		t.Fatalf("after update %+v", tk)
	}
	tl, _ := s.Timeline(ctx, id)
	var kinds []string
	for _, e := range tl {
		kinds = append(kinds, e.Kind+":"+e.Field)
		if e.Field == "body" && (e.Old != "" || e.New != "") {
			t.Error("the log must not copy the description")
		}
	}
	want := "created: field_changed:title field_changed:body status_changed:status field_changed:priority field_changed:assignee"
	if got := join(kinds); got != want {
		t.Fatalf("timeline %q\nwant      %q", got, want)
	}
	if err := s.Update(ctx, ana, id, 2, Fields{Title: "Login slow on Safari", Body: "b2", Status: "in_progress", Priority: prio("P2"), AssigneeID: some(ben)}); err != nil {
		t.Fatal(err)
	}
	if tl2, _ := s.Timeline(ctx, id); len(tl2) != len(tl) {
		t.Fatal("saving without changes must not add events")
	}
}

func join(ss []string) string {
	out := ""
	for i, s := range ss {
		if i > 0 {
			out += " "
		}
		out += s
	}
	return out
}

func TestCommentsJoinTheTimeline(t *testing.T) {
	s, ana, _ := setup(t)
	id, _ := s.Create(ctx, ana, Fields{Title: "t"})
	if err := s.AddComment(ctx, ana, id, "   "); field(err) != "comment" {
		t.Fatalf("empty comment: %v", err)
	}
	if err := s.AddComment(ctx, ana, 999, "x"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("comment on a missing ticket: %v", err)
	}
	if err := s.AddComment(ctx, ana, id, "Repro on staging."); err != nil {
		t.Fatal(err)
	}
	tl, _ := s.Timeline(ctx, id)
	if len(tl) != 2 || tl[1].Comment != "Repro on staging." || tl[1].ActorName != "Ana" {
		t.Fatalf("timeline %+v", tl)
	}
}

func TestLinksReadFromBothSidesAndRejectNonsense(t *testing.T) {
	s, ana, _ := setup(t)
	a, _ := s.Create(ctx, ana, Fields{Title: "API outage"})
	b, _ := s.Create(ctx, ana, Fields{Title: "Checkout broken"})
	if err := s.AddLink(ctx, ana, b, a, "blocked_by"); err != nil {
		t.Fatal(err)
	}
	la, _ := s.Links(ctx, a)
	lb, _ := s.Links(ctx, b)
	if len(la) != 1 || la[0].Label != "Blocks" || la[0].OtherID != b || len(lb) != 1 || lb[0].Label != "Blocked by" || lb[0].OtherKey() != "RSI-1" {
		t.Fatalf("links a=%+v b=%+v", la, lb)
	}
	for _, c := range []struct {
		id, other int64
		choice    string
	}{{a, a, "relates"}, {a, b, "blocks"}, {a, 99, "relates"}, {a, b, "nonsense"}, {b, a, "blocked_by"}} {
		if err := s.AddLink(ctx, ana, c.id, c.other, c.choice); field(err) != "link" {
			t.Errorf("%+v: want a link error, got %v", c, err)
		}
	}
	if err := s.AddLink(ctx, ana, a, b, "relates"); err != nil {
		t.Fatal(err)
	}
	if err := s.AddLink(ctx, ana, b, a, "relates"); field(err) != "link" {
		t.Fatal("relates is one link per pair, from either side")
	}
	if err := s.RemoveLink(ctx, ana, a, a, b, "blocks"); err != nil {
		t.Fatal(err)
	}
	if err := s.RemoveLink(ctx, ana, a, a, b, "blocks"); !errors.Is(err, ErrNotFound) {
		t.Fatal("removing twice must be not-found")
	}
	tl, _ := s.Timeline(ctx, b)
	if last := tl[len(tl)-1]; last.Kind != "unlinked" || last.Old != "Blocked by RSI-1" {
		t.Fatalf("unlink event %+v", last)
	}
}

func TestListFiltersSearchAndMyWork(t *testing.T) {
	s, ana, ben := setup(t)
	area, _ := s.SaveArea(ctx, 0, "Billing", "", some(ben), false)
	a, _ := s.Create(ctx, ana, Fields{Title: "Refund 50% off coupon", AreaID: some(area), Priority: prio("P1")}) // assigned to Ben by default
	b, _ := s.Create(ctx, ana, Fields{Title: "Footer colour", Priority: prio("P3")})
	c, _ := s.Create(ctx, ana, Fields{Title: "Old bug", Body: "under_score"})
	s.Update(ctx, ana, c, 1, Fields{Title: "Old bug", Body: "under_score", Status: "done"})
	s.W.Exec("UPDATE tickets SET assignee_id=NULL WHERE id=?", a) // now unassigned in Ben's area

	ids := func(f Filter) []int64 {
		ts, _, err := s.List(ctx, f)
		if err != nil {
			t.Fatal(err)
		}
		var out []int64
		for _, t := range ts {
			out = append(out, t.ID)
		}
		return out
	}
	eq := func(got []int64, want ...int64) bool {
		if len(got) != len(want) {
			return false
		}
		for i := range got {
			if got[i] != want[i] {
				return false
			}
		}
		return true
	}
	if got := ids(Filter{}); !eq(got, b, a) {
		t.Errorf("default (active, newest first): %v", got)
	}
	if got := ids(Filter{Status: "all"}); len(got) != 3 {
		t.Errorf("all: %v", got)
	}
	if got := ids(Filter{Priority: "P1"}); !eq(got, a) {
		t.Errorf("P1: %v", got)
	}
	if got := ids(Filter{Q: "50%"}); !eq(got, a) {
		t.Errorf("search treats %% literally: %v", got)
	}
	if got := ids(Filter{Q: "_", Status: "all"}); !eq(got, c) {
		t.Errorf("search treats _ literally: %v", got)
	}
	if got := ids(Filter{Q: "rsi-2"}); !eq(got, b) {
		t.Errorf("search by key: %v", got)
	}
	if got := ids(Filter{Assignee: "none"}); !eq(got, b, a) {
		t.Errorf("unassigned: %v", got)
	}
	w, _ := s.Work(ctx, ben)
	if w.Count != 0 || len(w.Unassigned) != 1 || w.Unassigned[0].ID != a {
		t.Errorf("Ben's work %+v", w)
	}
}

func TestAreaRenameAndArchiveBumpTheCorpusVersion(t *testing.T) {
	s, ana, _ := setup(t)
	version := func() (v int) {
		s.R.QueryRow("SELECT CAST(value AS INTEGER) FROM meta WHERE key='corpus_version'").Scan(&v)
		return
	}
	id, _ := s.SaveArea(ctx, 0, "Billing", "", sql.NullInt64{}, false)
	if _, err := s.SaveArea(ctx, 0, "billing", "", sql.NullInt64{}, false); field(err) != "name" {
		t.Fatal("names are unique regardless of case")
	}
	v0 := version()
	s.SaveArea(ctx, id, "Billing", "new description", sql.NullInt64{}, false)
	if version() != v0 {
		t.Fatal("a description change must not bump the corpus")
	}
	s.SaveArea(ctx, id, "Payments", "", sql.NullInt64{}, false)
	s.SaveArea(ctx, id, "Payments", "", sql.NullInt64{}, true)
	if version() != v0+2 {
		t.Fatalf("rename and archive must each bump: %d -> %d", v0, version())
	}
	if _, err := s.Create(ctx, ana, Fields{Title: "x", AreaID: some(id)}); field(err) != "area" {
		t.Fatal("an archived area cannot take new tickets")
	}
	if all, _ := s.Areas(ctx, true); len(all) != 1 || !all[0].Archived {
		t.Fatal("archived areas stay listed for admins")
	}
	if active, _ := s.Areas(ctx, false); len(active) != 0 {
		t.Fatal("archived areas are hidden from pickers")
	}
}
