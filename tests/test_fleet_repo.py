"""#316: the fleet-repo helpers live in one public module, every caller uses
it, and the scaffold is imported under one module name (one ScaffoldError)."""
from __future__ import annotations

import subprocess
import sys

import pytest

from scripts import fleet_repo
from scripts.drift_check import snapshot
from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import aggregate_search  # noqa: E402
import build_site  # noqa: E402


def _completed(returncode=0, stdout="", stderr=""):
    def run(cmd, *args, **kwargs):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)
    return run


# detect_repo_type ------------------------------------------------------------

def test_detect_repo_type_positive_markers(tmp_path):
    assert fleet_repo.detect_repo_type(tmp_path) == "unknown"
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    assert fleet_repo.detect_repo_type(tmp_path) == "mcp-server"
    (tmp_path / ".cursor-plugin").mkdir()
    (tmp_path / ".cursor-plugin" / "plugin.json").write_text("{}", encoding="utf-8")
    # plugin.json wins over an incidental package.json.
    assert fleet_repo.detect_repo_type(tmp_path) == "cursor-plugin"


def test_callers_share_the_helpers():
    from scripts import register_tool

    assert snapshot.detect_repo_type is fleet_repo.detect_repo_type
    assert snapshot.rmtree is fleet_repo.rmtree
    assert aggregate_search.rmtree is fleet_repo.rmtree
    assert aggregate_search.shallow_clone is fleet_repo.shallow_clone
    assert register_tool.fleet_repo is fleet_repo


# shallow_clone ---------------------------------------------------------------

def test_shallow_clone_success_runs_a_depth_one_clone(monkeypatch, tmp_path):
    seen = {}

    def run(cmd, *args, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    monkeypatch.setattr(fleet_repo.subprocess, "run", run)
    assert fleet_repo.shallow_clone("TMHSDigital/X", tmp_path / "x") is True
    assert seen["cmd"][:5] == ["git", "clone", "--quiet", "--depth", "1"]
    assert seen["cmd"][5] == "https://github.com/TMHSDigital/X.git"
    assert seen["kwargs"]["timeout"] == fleet_repo.CLONE_TIMEOUT_SECONDS
    assert seen["kwargs"]["encoding"] == "utf-8"


def test_shallow_clone_failure_returns_false(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fleet_repo.subprocess, "run", _completed(128, stderr="fatal: not found\n"))
    assert fleet_repo.shallow_clone("TMHSDigital/X", tmp_path / "x") is False
    assert "clone failed for TMHSDigital/X: fatal: not found" in capsys.readouterr().err


# gh_repo_about ---------------------------------------------------------------

def test_gh_repo_about_returns_the_json(monkeypatch):
    monkeypatch.setattr(fleet_repo.subprocess, "run", _completed(stdout='{"description": "d"}'))
    assert fleet_repo.gh_repo_about("TMHSDigital/X", "description") == {"description": "d"}


@pytest.mark.parametrize(
    "stderr,cause",
    [("HTTP 404: Not Found\nmore\n", "HTTP 404: Not Found"), ("", "gh exited 1")],
)
def test_gh_repo_about_nonzero_exit(monkeypatch, stderr, cause):
    monkeypatch.setattr(fleet_repo.subprocess, "run", _completed(1, stderr=stderr))
    with pytest.raises(fleet_repo.GhRepoViewError) as info:
        fleet_repo.gh_repo_about("TMHSDigital/X", "description")
    assert str(info.value) == cause and info.value.ran is True


def test_gh_repo_about_timeout(monkeypatch):
    def run(*_a, **_k):
        raise subprocess.TimeoutExpired(cmd="gh", timeout=60)
    monkeypatch.setattr(fleet_repo.subprocess, "run", run)
    with pytest.raises(fleet_repo.GhRepoViewError) as info:
        fleet_repo.gh_repo_about("TMHSDigital/X", "description")
    assert info.value.ran is False


def test_register_tool_keeps_its_warnings(monkeypatch, capsys):
    from scripts import register_tool

    monkeypatch.setattr(fleet_repo.subprocess, "run", _completed(1, stderr="HTTP 401\n"))
    assert register_tool.fetch_about("TMHSDigital/X") is None
    assert "gh could not read TMHSDigital/X (HTTP 401); using the checkout only" in capsys.readouterr().err

    def boom(*_a, **_k):
        raise FileNotFoundError("gh")
    monkeypatch.setattr(fleet_repo.subprocess, "run", boom)
    assert register_tool.fetch_about("TMHSDigital/X") is None
    assert "gh repo view failed for TMHSDigital/X: gh" in capsys.readouterr().err


# humanize_package_name -------------------------------------------------------

@pytest.mark.parametrize("name", ["@tmhs/godot-correctness-mcp", "steam-mcp", "Local-AI-MCP", ""])
def test_humanize_package_name_matches_the_site_builder(name):
    assert fleet_repo.humanize_package_name(name) == build_site._humanize_package_name(name)


# one scaffold module identity ------------------------------------------------

def test_scaffold_is_imported_under_one_name():
    pytest.importorskip("jinja2")
    from scaffold import generator
    from scripts import register_tool
    from scripts.drift_check.checks import workflow_content

    assert register_tool.generator is generator
    assert workflow_content._import_generator() is generator
    assert workflow_content._scaffold_errors() == (generator.ScaffoldError,)
    assert sys.modules.get("generator") is None


def test_resolve_repo_type_does_not_swallow_import_errors(monkeypatch, tmp_path):
    """The born-unknown guard must not silently turn off when the detector
    cannot be imported (the old blanket ``except Exception``)."""
    pytest.importorskip("jinja2")
    from scaffold import generator

    monkeypatch.setitem(sys.modules, "scripts.fleet_repo", None)
    with pytest.raises(ImportError):
        generator._resolve_repo_type(tmp_path, "cursor-plugin")
