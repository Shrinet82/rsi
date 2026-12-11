import pytest

from rsi.config import REPO_ROOT
from rsi.ownership import admin
from rsi.ownership.team import load_team

DATA = REPO_ROOT / "data"


def test_init_and_replace_log_and_bump(tmp_path, conn):
    admin.init_team(tmp_path, DATA / "team_v1.yaml", conn, "ana")
    assert load_team(tmp_path / "team.yaml").version == 1
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='init_team'").fetchone()[0] == 1
    assert admin.replace_team(tmp_path, DATA / "team_v2.yaml", conn, "ana", "2027-02-22T00:00:00") == 2
    assert load_team(tmp_path / "team.yaml").version == 2
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='replace_team'").fetchone()[0] == 1


def test_non_admin_is_refused(tmp_path, conn):
    admin.init_team(tmp_path, DATA / "team_v1.yaml", conn, "ana")
    for actor in ("fay", "ben", "mallory"):
        with pytest.raises(admin.NotAdmin):
            admin.replace_team(tmp_path, DATA / "team_v2.yaml", conn, actor, "2027-02-22T00:00:00")
    assert load_team(tmp_path / "team.yaml").version == 1
