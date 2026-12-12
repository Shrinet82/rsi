import ast
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "rsi"


def py_files(sub=""):
    return [p for p in (SRC / sub).rglob("*.py")] if (SRC / sub).exists() else []


def imports(path):
    tree = ast.parse(path.read_text())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module == "rsi":
            out |= {f"rsi.{a.name}" for a in n.names}  # `from rsi import kill` imports rsi.kill
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module)
    return out


def test_triage_imports_nothing_from_sim():
    for p in py_files("triage"):
        assert not [m for m in imports(p) if m == "rsi.sim" or m.startswith("rsi.sim.")], p


def test_optimizer_imports_only_stdlib_interfaces_and_kill():
    import sys

    allowed = {"rsi.interfaces", "rsi.kill"}
    for p in py_files("optimizer"):  # passes while the package does not exist yet
        for m in imports(p):
            top = m.split(".")[0]
            assert top in sys.stdlib_module_names or m in allowed, (p, m)


WRITE = re.compile(r"write_text|write_bytes|copyfile|shutil\.copy|open\([^)]*[\"']w|os\.replace|rename\(")


def offending(files, needle):
    bad = []
    for p in files:
        for line in p.read_text().splitlines():
            if needle in line and WRITE.search(line):
                bad.append((p.name, line.strip()))
    return bad


def test_only_the_admin_writer_writes_team_yaml():
    others = [p for p in py_files() if p.name != "admin.py"]
    assert offending(others, "team.yaml") == []


def test_only_the_audit_reader_and_sets_touch_audit_set_files():
    pat = re.compile(r"sets\[[\"']audit_|audit_(pre|post)\.jsonl|\{k\}\.jsonl")
    bad = [p.name for p in py_files() if p.name not in ("audit_reader.py", "sets.py") and pat.search(p.read_text())]
    assert bad == []


def test_only_the_promoter_writes_bundles_and_active():
    others = [p for p in py_files() if p.name != "promote.py"]
    assert offending(others, "ACTIVE") == [] and offending(others, "bundles") == []
