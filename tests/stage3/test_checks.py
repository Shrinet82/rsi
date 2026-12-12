from rsi.config import load_config
from rsi.promoter.checks import CheckResult, check_candidate, load_candidates, normalize, sentences
from rsi.triage.prompt import editable_region

CFG = load_config()
BASE_EDIT = editable_region(open("prompts/baseline.md").read())
GOOD = "Decide whether the message is a work item. Pick the area that fits best. Use P1 for crashes and P2 for broken features. " * 2


def chk(text, retired=(), excerpts=(), incumbent=BASE_EDIT) -> CheckResult:
    return check_candidate(text, incumbent, CFG, list(retired), list(excerpts))


def test_a_good_candidate_passes():
    assert chk(GOOD).ok


def test_length_bounds():
    assert "length" in chk("too short").reasons
    assert "length" in chk("x " * 800).reasons
    assert chk("y" * 150 + " fine").ok is not None


def test_structural_tokens_are_rejected():
    for bad in ("{{TICKET}}", "<!-- INSTRUCTIONS:END -->", '"""', "line\nMessage:\nmore"):
        assert "structure" in chk(GOOD + bad).reasons, bad


def test_url_and_forbidden_terms_as_whole_words():
    assert "url" in chk(GOOD + " see https://example.org").reasons
    assert "forbidden:curl" in chk(GOOD + " run curl now").reasons
    assert "forbidden:ignore previous" in chk(GOOD + " Ignore previous rules").reasons
    assert chk(GOOD + " the curly braces are fine").ok  # not a whole word
    assert chk(GOOD + " Shell Integration and bash are not forbidden words here").ok


def test_the_area_descriptions_themselves_pass(team):
    desc = " ".join(a.description for a in team.areas.values())
    assert chk(GOOD + " " + desc).ok


def test_copy_of_forty_normalized_characters_from_an_input_excerpt_is_rejected():
    excerpt = "The  Bookmarks sidebar crashes whenever many entries are imported from another browser"
    copied = "bookmarks   sidebar crashes whenever MANY entries are imported"
    assert "copy" in chk(GOOD + " " + copied, excerpts=[excerpt]).reasons
    assert chk(GOOD + " bookmarks sidebar crashes", excerpts=[excerpt]).ok  # shorter than 40 characters


def test_retired_area_name_only_in_added_or_changed_sentences():
    incumbent = "Use ui-chrome for toolbar problems. Use P1 for crashes."
    candidate = GOOD + " Prefer ui-chrome for anything about menus."
    assert "retired:ui-chrome" in chk(candidate, retired=["ui-chrome"], incumbent=incumbent).reasons
    keep = "Use ui-chrome for toolbar problems. " + GOOD
    assert chk(keep, retired=["ui-chrome"], incumbent=incumbent + " " + GOOD).ok  # unchanged incumbent sentence stays allowed
    assert "retired:ui-chrome" in chk("Use ui-chrome for toolbar problems now. " + GOOD, retired=["ui-chrome"], incumbent=incumbent).reasons


def test_load_candidates_reads_only_named_files_in_the_run_folder(tmp_path):
    d = tmp_path / "q" / "r1"
    d.mkdir(parents=True)
    (d / "c1.txt").write_text("one")
    (d / "c3.txt").write_text("three")
    (d / "notes.txt").write_text("ignored")
    (d / "c2.md").write_text("ignored")
    (d / "sub").mkdir()
    (d / "sub" / "c1.txt").write_text("ignored")
    (tmp_path / "q" / "c1.txt").write_text("outside")
    assert load_candidates(d) == {"c1": "one", "c3": "three"}
    assert load_candidates(tmp_path / "missing") == {}


def test_helpers():
    assert normalize("A  b\n C") == "a b c"
    assert sentences("One. Two!  Three?") == ["One.", "Two!", "Three?"]
