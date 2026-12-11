import pytest

from rsi.config import REPO_ROOT
from rsi.triage.prompt import MESSAGE_LINE, TemplateError, editable_region, render, replace_editable, validate_template

BASE = (REPO_ROOT / "prompts" / "baseline.md").read_text()


def test_baseline_is_valid_and_names_output_keys():
    validate_template(BASE)
    first = BASE.splitlines()[0]
    assert all(k in first for k in ("is_ticket", "area", "priority"))
    assert 150 <= len(editable_region(BASE)) <= 1500


def test_render_leaves_no_placeholders_and_splits_at_message_line(team):
    system, user = render(BASE, team, "Sync is broken")
    assert "{{" not in system + user
    assert user.splitlines()[0] == MESSAGE_LINE and "Sync is broken" in user
    assert all(f"- {n}: " in system for n in team.areas)


def test_ticket_cannot_inject_placeholders_or_triple_quotes(team):
    _, user = render(BASE, team, 'text {{AREAS}} """ evil')
    assert "{{AREAS}}" in user  # kept literally: never re-substituted
    assert user.count('"""') == 2  # only the template's own pair


def test_arm_b_examples_are_clean_and_limited(team):
    ex = [("line one\nline two " + "x" * 400, "sync", "P1")] * 3
    system, user = render(BASE, team, "q", ex, example_chars=300)
    lines = [x for x in system.splitlines() if x.startswith("Example message:")]
    assert len(lines) == 3 and all("\n" not in x and len(x) < 360 for x in lines)
    assert user.splitlines()[0] == MESSAGE_LINE  # example lines never confuse the split


def test_split_uses_last_message_line(team):
    t = BASE.replace("{{EXAMPLES}}", "Message:")  # a stray earlier line equal to Message:
    system, user = render(t, team, "q")
    assert user.startswith("Message:\n\"\"\"")


def test_validate_rejects_bad_templates():
    with pytest.raises(TemplateError):
        validate_template(BASE.replace("{{TICKET}}", ""))
    with pytest.raises(TemplateError):
        validate_template(replace_editable(BASE, "uses {{AREAS}} inside"))
    with pytest.raises(TemplateError):
        validate_template(BASE + "{{TICKET}}")


def test_replace_editable_keeps_everything_else():
    new = replace_editable(BASE, "Only this text.")
    assert editable_region(new) == "Only this text."
    assert new.splitlines()[0] == BASE.splitlines()[0] and new.endswith(BASE[BASE.index("<!-- INSTRUCTIONS:END -->") :])
