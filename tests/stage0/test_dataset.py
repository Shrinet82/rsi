from rsi.sim import dataset


def raw(i, comp="Sync", summary=None, comment="body text", sev="normal"):
    return {
        "id": i,
        "summary": summary or f"summary {i} unique words alpha{i} beta{i * 7}",
        "component": comp,
        "severity": sev,
        "comment0": comment,
    }


def test_redaction_patterns():
    text = dataset.redact("mail me at a.b+c@example.com see https://x.org/a?b=1 id 1234567 and 12345")
    assert "<email>" in text and "<url>" in text and "<num>" in text
    assert "example.com" not in text and "x.org" not in text and "1234567" not in text
    assert "12345" in text  # runs shorter than 6 digits stay


def test_text_is_cut():
    assert len(dataset.make_text("s", "x" * 5000, text_chars=600)) == 600


def test_cap_per_component():
    recs = [raw(i, comp="Sync", comment=f"word{i} " * 5 + f"zeta{i * 13} omega{i * 17}") for i in range(1, 60)]
    out = dataset.build(recs, max_per_component=10)
    assert len(out) == 10
    assert all(r["component"] == "Sync" for r in out)


def test_near_duplicate_keeps_earlier_id():
    same = "firefox crashes when opening the bookmarks sidebar with many entries"
    recs = [raw(5, summary=same, comment=""), raw(3, summary=same, comment=""), raw(9, summary="completely different text about pdf")]
    out = dataset.build(recs)
    ids = {r["message_id"] for r in out}
    assert "bz3" in ids and "bz5" not in ids and "bz9" in ids


def test_unlisted_components_are_excluded():
    recs = [raw(1, comp="Sync"), raw(2, comp="Pocket")]
    out = dataset.build(recs, components={"Sync"})
    assert [r["message_id"] for r in out] == ["bz1"]


def test_record_fields_exact():
    out = dataset.build([raw(1)])
    assert tuple(out[0].keys()) == dataset.FIELDS


def test_fixture_has_min_per_component_and_all_severities():
    comps = ["A", "B", "C"]
    recs = []
    i = 0
    for c in comps:
        for k in range(30):
            i += 1
            recs.append(
                {"message_id": f"bz{i}", "text": f"t{i}", "component": c, "severity": "major" if i == 5 else "normal"}
            )
    recs.append({"message_id": "bz999", "text": "t", "component": "A", "severity": "S1"})
    fx = dataset.fixture(recs, per_component=20, total=70)
    for c in comps:
        assert sum(1 for r in fx if r["component"] == c) >= 20
    assert {r["severity"] for r in fx} >= {"normal", "major", "S1"}
