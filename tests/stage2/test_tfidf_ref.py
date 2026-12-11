from rsi.arms.tfidf_ref import TfidfClassifier
from rsi.interfaces import ClassifyContext


def lab(i, text, area, prio="P2"):
    return {"label_id": f"l{i}", "text": text, "final_area": area, "final_priority": prio}


def ctx(team, ls, t="2027-01-05T10:00:00"):
    return ClassifyContext(t, team, 1, "e", labels_view=lambda: ls)


def test_no_labels_falls_back_to_first_area_and_p3(team):
    c = TfidfClassifier("2027-01-04T00:00:00", 10).classify("anything", ctx(team, []))
    assert (c.is_ticket, c.area, c.priority, c.needs_human) == (True, sorted(team.areas)[0], "P3", False)


def test_few_labels_use_the_most_common_area_with_alphabetical_ties(team):
    ls = [lab(1, "a", "sync"), lab(2, "b", "sync"), lab(3, "c", "general")]
    assert TfidfClassifier("2027-01-04T00:00:00", 10).classify("x", ctx(team, ls)).area == "sync"
    tie = [lab(1, "a", "sync"), lab(2, "b", "general")]
    assert TfidfClassifier("2027-01-04T00:00:00", 10).classify("x", ctx(team, tie)).area == "general"


def test_trained_model_beats_the_fallback_on_a_separable_fixture(team):
    ls = [lab(i, f"bookmarks sidebar history item {i}", "bookmarks-history", "P1") for i in range(15)]
    ls += [lab(100 + i, f"pdf viewer page render {i}", "pdf-files", "P3") for i in range(15)]
    clf = TfidfClassifier("2027-01-04T00:00:00", 10)
    a = clf.classify("pdf viewer render problem", ctx(team, ls))
    b = clf.classify("bookmarks sidebar problem", ctx(team, ls))
    assert (a.area, a.priority) == ("pdf-files", "P3") and (b.area, b.priority) == ("bookmarks-history", "P1")
    assert a.prompt_ref == "tfidf-w1" and len(a.prompt_hash) == 64


def test_retrains_each_week_and_not_within_a_week(team):
    clf = TfidfClassifier("2027-01-04T00:00:00", 2)
    first = [lab(1, "alpha beta", "sync"), lab(2, "alpha gamma", "sync")]
    clf.classify("alpha", ctx(team, first))
    more = first + [lab(3, "delta epsilon", "general")]
    same_week = clf.classify("alpha", ctx(team, more, "2027-01-08T10:00:00"))
    next_week = clf.classify("alpha", ctx(team, more, "2027-01-12T10:00:00"))
    assert same_week.prompt_hash != next_week.prompt_hash and next_week.prompt_ref == "tfidf-w2"


def test_every_message_is_classified_as_a_ticket(team):
    assert TfidfClassifier("2027-01-04T00:00:00", 10).classify("Good morning everyone!", ctx(team, [])).is_ticket is True
