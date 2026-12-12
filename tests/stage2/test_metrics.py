
from rsi.db import init_episode_db
from rsi.interfaces import ScoreRow
from rsi.db import insert_scores
from rsi.experiment import metrics as m


def row(mid, t, joint=1, area=1, prio=1, chatter=False, fp=None, truth_area="sync", owner_ok=None, kind="stream", set_name="stream", ref="0001"):
    r = ScoreRow(kind=kind, set_name=set_name, prompt_ref=ref, message_id=mid, policy_version=1, is_chatter=int(chatter), sim_time=t,
                 truth_area=None if chatter else truth_area)
    if chatter:
        r.false_positive = fp
    else:
        r.joint_ok, r.area_ok, r.priority_ok, r.owner_ok = joint, area, prio, owner_ok
    return r


def db(tmp_path, rows):
    c = init_episode_db(tmp_path / "x.db")
    insert_scores(c, rows)
    return c


def test_accuracies_count_wrong_for_needs_human_and_ignore_chatter(tmp_path):
    rows = [row("a", "2027-01-05T10:00:00"), row("b", "2027-01-05T11:00:00", joint=0, area=0, prio=1),
            row("c", "2027-01-05T12:00:00", joint=0, area=0, prio=0), row("ch", "2027-01-05T13:00:00", chatter=True, fp=0)]
    rs = m.fetch(db(tmp_path, rows), "stream")
    assert m.joint_accuracy(rs) == 1 / 3 and m.area_accuracy(rs) == 1 / 3 and m.priority_accuracy(rs) == 2 / 3


def test_false_positive_rate_and_owner_accuracy(tmp_path):
    rows = [row("c1", "2027-01-05T10:00:00", chatter=True, fp=1), row("c2", "2027-01-05T11:00:00", chatter=True, fp=0),
            row("t1", "2027-01-05T12:00:00", owner_ok=1), row("t2", "2027-01-05T13:00:00", owner_ok=0), row("t3", "2027-01-05T14:00:00")]
    rs = m.fetch(db(tmp_path, rows), "stream")
    assert m.false_positive_rate(rs) == 0.5 and m.owner_accuracy(rs) == 0.5


def test_per_area_and_weekly_series(tmp_path):
    rows = [row("a", "2027-01-05T10:00:00", truth_area="sync"), row("b", "2027-01-06T10:00:00", joint=0, truth_area="sync"),
            row("c", "2027-01-12T10:00:00", truth_area="general")]
    rs = m.fetch(db(tmp_path, rows), "stream")
    assert m.per_area_accuracy(rs) == {"general": (1.0, 1), "sync": (0.5, 2)}
    assert m.weekly_series(rs, "2027-01-04T00:00:00") == [(1, 0.5, 2), (2, 1.0, 1)]


def test_fetch_filters_by_set_and_prompt(tmp_path):
    rows = [row("a", "2027-01-05T10:00:00", kind="gate_a", set_name="gate_a_v1", ref="0001"),
            row("a", "2027-01-05T10:00:00", kind="gate_a", set_name="gate_a_v1", ref="r1:c1")]
    c = db(tmp_path, rows)
    assert len(m.fetch(c, "gate_a", "gate_a_v1")) == 2 and len(m.fetch(c, "gate_a", "gate_a_v1", "r1:c1")) == 1


def synthetic(pre_acc, post_accs, drift="2027-02-22T00:00:00"):
    """Joint flags: 120 tickets before the drift at pre_acc, then blocks of 60 tickets with the given accuracies."""
    rows, i = [], 0
    from datetime import datetime, timedelta

    t = datetime.fromisoformat(drift) - timedelta(days=20)
    for k in range(120):
        i += 1
        rows.append(row(f"p{i}", (t + timedelta(minutes=k)).isoformat(timespec="seconds"), joint=int(k < pre_acc * 120)))
    t = datetime.fromisoformat(drift) + timedelta(hours=1)
    for b, acc in enumerate(post_accs):
        for k in range(60):
            i += 1
            rows.append(row(f"q{i}", (t + timedelta(minutes=b * 60 + k)).isoformat(timespec="seconds"), joint=int(k < acc * 60)))
    return rows


def test_recovery_after_a_dip(tmp_path):
    rows = m.fetch(db(tmp_path, synthetic(0.6, [0.2, 0.2, 0.6, 0.6])), "stream")
    r = m.recovery(rows, "2027-02-22T00:00:00", "2027-01-04T00:00:00", pre_weeks=4, window=60, tolerance_points=3)
    assert abs(r.pre_level - 0.6) < 1e-9
    assert r.tickets_to_recover is not None and 120 < r.tickets_to_recover <= 240 and r.censored_at == 240


def test_arm_that_never_recovers_is_censored(tmp_path):
    rows = m.fetch(db(tmp_path, synthetic(0.6, [0.2, 0.2, 0.2])), "stream")
    r = m.recovery(rows, "2027-02-22T00:00:00", "2027-01-04T00:00:00", 4, 60, 3)
    assert r.tickets_to_recover is None and r.censored_at == 180


def test_recovery_without_pre_data_is_undefined(tmp_path):
    rows = m.fetch(db(tmp_path, [row("a", "2027-03-01T10:00:00")]), "stream")
    assert m.recovery(rows, "2027-02-22T00:00:00", "2027-01-04T00:00:00", 4, 60, 3).pre_level is None




def test_report_summarises_a_real_small_run(tmp_path):
    from rsi.config import REPO_ROOT, load_config
    from rsi.experiment.report import main, render
    from rsi.sim.runner import Runner

    for n in ("team_v1.yaml", "team_v2.yaml", "policy_v1.yaml", "policy_v2.yaml", "chatter.txt"):
        (tmp_path / "data").mkdir(exist_ok=True)
        (tmp_path / "data" / n).write_bytes((REPO_ROOT / "data" / n).read_bytes())
    (tmp_path / "prompts").mkdir(exist_ok=True)
    (tmp_path / "prompts" / "baseline.md").write_bytes((REPO_ROOT / "prompts" / "baseline.md").read_bytes())
    cfg = load_config(profile="small")
    Runner(cfg, "r", "fake", REPO_ROOT / "tests/fixtures/tickets_small.jsonl", 0.55, root=tmp_path).run_seed(101, ["A", "D"])
    text = render(tmp_path / "runs" / "r", cfg)
    rows = [x for x in text.splitlines() if x.startswith("| A") or x.startswith("| D")]
    assert len(rows) == 2 and "done" in rows[0] and "n/a" in rows[1]  # arm D has no chatter false-positive rate
    assert main(["--experiment-id", "r", "--root", str(tmp_path), "--profile", "small"]) == 0


def test_changed_sentences_shows_added_and_removed_text():
    from rsi.config import REPO_ROOT
    from rsi.experiment.report import changed_sentences
    from rsi.promoter.assemble import assemble

    base = (REPO_ROOT / "prompts/baseline.md").read_text()
    child = assemble(base, "Keep this first sentence. Add this new one.")
    parent = assemble(base, "Keep this first sentence. Drop this old one.")
    assert changed_sentences(parent, child) == (["Add this new one."], ["Drop this old one."])


def test_report_lists_promotions_for_arm_c(tmp_path):
    from rsi.config import REPO_ROOT, load_config
    from rsi.experiment.report import render
    from rsi.sim.runner import Runner

    for rel in ("data/team_v1.yaml", "data/team_v2.yaml", "data/policy_v1.yaml", "data/policy_v2.yaml", "data/chatter.txt",
                "prompts/baseline.md", "prompts/templates/proposer_summarize.md", "prompts/templates/proposer_rewrite.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((REPO_ROOT / rel).read_bytes())
    cfg = load_config(profile="small", overrides={"trigger_min_labels": 5, "trigger_min_gap_weeks": 1})
    Runner(cfg, "r", "fake", REPO_ROOT / "tests/fixtures/tickets_small.jsonl", 0.55, root=tmp_path).run_seed(101, ["C"])
    text = render(tmp_path / "runs" / "r", cfg)
    assert "## Promotions" in text and "bundle 0002" in text and "+ " in text
