import pytest

from rsi.config import REPO_ROOT
from rsi.promoter.assemble import assemble
from rsi.triage.prompt import BEGIN, END, TemplateError, editable_region, render, validate_template

BASE = (REPO_ROOT / "prompts" / "baseline.md").read_text()


def test_only_the_editable_region_changes():
    out = assemble(BASE, "New rule one. New rule two.")
    assert editable_region(out) == "New rule one. New rule two."
    assert out.splitlines()[0] == BASE.splitlines()[0]
    assert out.split(END)[1] == BASE.split(END)[1]
    validate_template(out)


def test_the_result_renders(team):
    system, user = render(assemble(BASE, "Something useful for the sorting."), team, "a ticket")
    assert "{{" not in system + user and user.startswith("Message:")


@pytest.mark.parametrize("bad", ["uses {{TICKET}} here", f"has {BEGIN} inside", f"has {END} inside"])
def test_structural_violations_are_rejected(bad):
    with pytest.raises(TemplateError):
        assemble(BASE, bad)
