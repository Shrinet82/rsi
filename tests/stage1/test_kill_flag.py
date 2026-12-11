import pytest

from rsi import kill
from rsi.interfaces import KillRefused


def test_kill_flag(tmp_path):
    assert not kill.is_killed(tmp_path)
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "KILL").write_text("")
    assert kill.is_killed(tmp_path)
    with pytest.raises(KillRefused):
        kill.check(tmp_path)


def test_default_path_is_under_repo_root():
    from rsi.config import REPO_ROOT

    assert kill.kill_path() == REPO_ROOT / "runs" / "KILL"
