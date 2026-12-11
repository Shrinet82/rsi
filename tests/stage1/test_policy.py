import json

from rsi.config import REPO_ROOT
from rsi.sim.policy import PolicySet, load_policy

DATA = REPO_ROOT / "data"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "tickets_small.jsonl"


def test_moved_components_differ_and_others_identical():
    v1, v2 = load_policy(DATA / "policy_v1.yaml"), load_policy(DATA / "policy_v2.yaml")
    moved = {"Tabbed Browser", "Toolbars and Customization", "Keyboard Navigation", "Menus", "Theme", "New Tab Page"}
    for comp in v1.components():
        a1, a2 = v1.answer(comp, "normal")[0], v2.answer(comp, "normal")[0]
        assert (a1 != a2) == (comp in moved)
    assert v2.answer("Menus", "normal")[0] == "theme-menus"
    assert v2.answer("Tabbed Browser", "normal")[0] == "tabs-toolbars"
    assert v1.answer("Tabbed Browser", "normal")[0] == "ui-chrome"


def test_unlisted_component_is_excluded():
    assert load_policy(DATA / "policy_v1.yaml").answer("Pocket", "normal") is None


def test_every_fixture_severity_maps_and_unknown_uses_star():
    p = load_policy(DATA / "policy_v1.yaml")
    sev = {json.loads(x)["severity"] for x in FIXTURE.read_text().splitlines()}
    for s in sev:
        assert p.answer("Sync", s)[1] in ("P1", "P2", "P3")
    assert p.answer("Sync", "totally-new-value")[1] == "P3"
    assert p.answer("Sync", "S2")[1] == "P1" and p.answer("Sync", "normal")[1] == "P2"


def test_policy_at_time_follows_drift(history):
    ps = PolicySet.from_data(DATA, history.drift_time)
    assert ps.at("2027-02-21T23:59:59").version == 1
    assert ps.at("2027-02-22T00:00:00").version == 2


def test_truth_owner_uses_team_at_posting_time(history):
    ps = PolicySet.from_data(DATA, history.drift_time)
    rec = {"component": "Menus", "severity": "normal"}
    assert ps.truth(history, rec, 1, "2027-01-10T00:00:00").owner == "eve"  # ui-chrome owner in version 1
    assert ps.truth(history, rec, 2, "2027-03-01T00:00:00").owner == "dev"  # theme-menus owner in version 2
