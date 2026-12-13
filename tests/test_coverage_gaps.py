"""#189: tests for branches that had none: --fix's skip rules and failure
paths, the git timeout message, aggregate_search's partial refresh and
source-scan fallback, and sync_from_registry's CLI."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import sync_from_registry as sync
from scripts.drift_check import cli, snapshot
from scripts.drift_check.models import Finding, RepoConfig, RepoSnapshot
from scripts.drift_check.semver import parse_version
from tests.conftest import REPO_ROOT

SCRIPTS_DIR = REPO_ROOT / "scripts"
META = parse_version("1.10.1")


def _snap():
    return RepoSnapshot(slug="repo", repo_type="cursor-plugin", files={}, meta_version=META,
                        meta_commit="sha", config=RepoConfig(slug="repo", repo_type="cursor-plugin"))


def _skill(repo: Path, name: str, version: str = "") -> Path:
    path = repo / "skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = f"standards-version: {version}\n" if version else ""
    path.write_text(f"---\nname: {name}\n{extra}---\nbody\n", encoding="utf-8")
    return path


def _vs(name, severity, message, code=None):
    return Finding(repo="repo", file=Path(f"skills/{name}/SKILL.md"), check="version-signal",
                   severity=severity, message=message, code=code)


# ------------------------------ --fix branches ------------------------------

def test_fix_leaves_warn_and_pragma_skipped_findings_alone(tmp_path):
    repo = tmp_path / "repo"
    newer = _skill(repo, "newer", "9.9.0")
    skipped = _skill(repo, "skipped", "1.0.0")
    before = (newer.read_text(encoding="utf-8"), skipped.read_text(encoding="utf-8"))
    findings = [
        _vs("newer", "warn", "tool is newer than meta"),
        # Selected on the stable code, not the wording (#359).
        _vs("skipped", "info", "ignored on request", code="pragma-skipped"),
        Finding(repo="repo", file=Path("README.md"), check="stale-counts", severity="warn", message="x"),
    ]
    assert cli._apply_fixes_live([_snap()], [repo], findings, SCRIPTS_DIR, META) == 0
    assert (newer.read_text(encoding="utf-8"), skipped.read_text(encoding="utf-8")) == before


def test_fix_rewrites_an_info_patch_difference(tmp_path):
    repo = tmp_path / "repo"
    skill = _skill(repo, "patchy", "1.10.0")
    findings = [_vs("patchy", "info", "patch differs from meta")]
    assert cli._apply_fixes_live([_snap()], [repo], findings, SCRIPTS_DIR, META) == 1
    assert "standards-version: 1.10.1" in skill.read_text(encoding="utf-8")


def test_fix_with_empty_scripts_dir_is_a_tool_error(tmp_path):
    with pytest.raises(SystemExit) as exc:
        cli._apply_fixes_live([_snap()], [tmp_path], [], tmp_path / "empty", META)
    assert exc.value.code == 2


def test_failing_fix_script_counts_nothing_and_warns(tmp_path, capsys):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("add_frontmatter.py", "add_comment_marker.py"):
        (scripts / name).write_text("import sys\nprint('boom', file=sys.stderr)\nsys.exit(3)\n", encoding="utf-8")
    repo = tmp_path / "repo"
    _skill(repo, "a")
    findings = [_vs("a", "error", "missing standards-version")]
    assert cli._apply_fixes_live([_snap()], [repo], findings, scripts, META) == 0
    assert "warning: fix failed" in capsys.readouterr().err


# ---------------------------- git timeout message ---------------------------

def test_git_timeout_is_reported_with_secrets_redacted(monkeypatch):
    def boom(*_a, **_k):
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)
    monkeypatch.setattr(snapshot.subprocess, "run", boom)
    with pytest.raises(snapshot.RemoteSnapshotError) as exc:
        snapshot._run_git(["clone", "https://x-access-token:SECRET123@github.com/o/r.git"], redact=("SECRET123",))
    message = str(exc.value)
    assert "timed out" in message and "SECRET123" not in message


# ------------------------------ aggregate_search ----------------------------

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import aggregate_search  # noqa: E402


def _registry(tmp_path: Path) -> Path:
    path = tmp_path / "registry.json"
    path.write_text(json.dumps([
        {"name": "A", "slug": "a", "repo": "o/a", "description": "d", "type": "mcp-server",
         "topics": [], "homepage": ""},
        {"name": "B", "slug": "b", "repo": "o/b", "description": "d", "type": "cursor-plugin",
         "topics": [], "homepage": ""},
    ]), encoding="utf-8")
    return path


def test_partial_refresh_keeps_prior_names_for_repos_without_a_checkout(tmp_path):
    existing = {"b": {"slug": "b", "skills": ["Old Skill"], "rules": ["Old Rule"], "mcpTools": []}}
    index = aggregate_search.build_index(_registry(tmp_path), {}, existing)
    b = next(e for e in index if e["slug"] == "b")
    assert b["skills"] == ["Old Skill"] and b["rules"] == ["Old Rule"]


def test_mcp_tool_names_fall_back_to_the_source_scan(tmp_path):
    repo = tmp_path / "a"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "server.ts").write_text(
        'server.registerTool("alpha_tool", {}, async () => ({}));\n'
        'server.registerTool("beta_tool", {}, async () => ({}));\n', encoding="utf-8")
    index = aggregate_search.build_index(_registry(tmp_path), {"a": repo})
    a = next(e for e in index if e["slug"] == "a")
    assert a["mcpTools"] == ["alpha_tool", "beta_tool"]


def test_written_index_is_script_safe(tmp_path):
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps([{"name": "X</script>&<b>", "slug": "x", "repo": "o/x", "description": "d",
                                "type": "mcp-server", "topics": [], "homepage": ""}]), encoding="utf-8")
    out = tmp_path / "out.json"
    proc = subprocess.run([sys.executable, str(REPO_ROOT / "site-template" / "aggregate_search.py"),
                           "--registry", str(reg), "--out", str(out)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    raw = out.read_text(encoding="utf-8")
    assert "</script>" not in raw and "<b>" not in raw and "&" not in raw
    assert raw == sync.render_search_index(json.loads(raw)) + "\n"


# --------------------------- sync_from_registry CLI --------------------------

def _catalog(tmp_path: Path) -> Path:
    root = tmp_path / "catalog"
    root.mkdir()
    for rel in ("registry.json", "README.md", "CLAUDE.md", "VERSION"):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    shutil.copytree(REPO_ROOT / "docs", root / "docs")
    shutil.copytree(REPO_ROOT / "standards", root / "standards")
    return root


def test_check_fails_on_drift_and_passes_after_a_write(tmp_path, monkeypatch):
    root = _catalog(tmp_path)
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    registry[0]["description"] = "A changed description."
    (root / "registry.json").write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    monkeypatch.setattr(sync, "REPO_ROOT", root)
    monkeypatch.setattr(sync, "SEARCH_INDEX_PATH", root / "docs" / "search-index.json")
    assert sync.main(["--check"]) == 1
    sync.main([])
    assert sync.main(["--check"]) == 0


def test_about_command_uses_the_aggregate_totals():
    entries = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
    stats = sync.aggregate_stats(entries)
    cmd = sync.about_command(entries)
    for value in (stats["repos"], stats["skills"], stats["rules"], stats["mcpTools"]):
        assert str(value) in cmd
