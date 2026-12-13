"""#208: fleet scripts treat one slow or unreachable repo as a per-repo miss,
not a crash, and clean up temp clones even when git left read-only files."""
from __future__ import annotations

import os
import stat
import subprocess
import sys

import pytest

from scripts import check_fleet_about as cfa
from scripts import fleet_repo
from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))


def _raise(exc):
    def run(*_args, **_kwargs):
        raise exc
    return run


@pytest.mark.parametrize(
    "exc",
    [subprocess.TimeoutExpired(cmd="git clone", timeout=300), FileNotFoundError("git")],
)
def test_shallow_clone_returns_false_instead_of_raising(monkeypatch, tmp_path, capsys, exc):
    monkeypatch.setattr(fleet_repo.subprocess, "run", _raise(exc))
    assert fleet_repo.shallow_clone("TMHSDigital/X", tmp_path / "x") is False
    assert "TMHSDigital/X" in capsys.readouterr().err


def test_rmtree_removes_read_only_files(tmp_path):
    root = tmp_path / "clone"
    pack = root / ".git" / "objects" / "pack"
    pack.mkdir(parents=True)
    f = pack / "pack-abc.pack"
    f.write_bytes(b"x")
    os.chmod(f, stat.S_IREAD)
    fleet_repo.rmtree(root)
    assert not root.exists()


@pytest.mark.parametrize(
    "exc",
    [subprocess.TimeoutExpired(cmd="gh repo view", timeout=60), FileNotFoundError("gh")],
)
def test_fetch_repo_returns_error_instead_of_raising(monkeypatch, capsys, exc):
    monkeypatch.setattr(fleet_repo.subprocess, "run", _raise(exc))
    live = cfa.fetch_repo("TMHSDigital/X")
    assert live == {"error": str(exc)}
    assert "TMHSDigital/X" in capsys.readouterr().err
    # compare() reports it as an unreadable repo with the cause, so the report goes on.
    assert cfa.compare({"repo": "TMHSDigital/X"}, live) == [f"{cfa.UNREADABLE}: {exc}"]
