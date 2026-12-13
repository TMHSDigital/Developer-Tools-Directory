"""#159: registry counts are checked against real checkouts, and the MCP-tool
source scanner finds tools it used to miss."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import aggregate_search as ag  # noqa: E402

yaml = pytest.importorskip("yaml")


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def _plugin(tmp_path: Path, name: str, skills: int, rules: int, tools: int | None) -> Path:
    files = {f"skills/s{i}/SKILL.md": "---\nname: s\n---\n" for i in range(skills)}
    files.update({f"rules/r{i}.mdc": "---\ndescription: r\n---\n" for i in range(rules)})
    if tools is not None:
        files["mcp-tools.json"] = json.dumps([{"name": f"t{i}"} for i in range(tools)])
    return _write(tmp_path / name, files)


def _registry(**counts) -> list[dict]:
    return [{"slug": slug, "skills": s, "rules": r, "mcpTools": m} for slug, (s, r, m) in counts.items()]


def _index(registry, repo_dirs):
    path = Path(repo_dirs[next(iter(repo_dirs))]).parent / "registry.json"
    full = [{**t, "name": t["slug"], "repo": f"o/{t['slug']}"} for t in registry]
    path.write_text(json.dumps(full), encoding="utf-8")
    return path, ag.build_index(path, repo_dirs)


def test_matching_counts_report_nothing(tmp_path):
    dirs = {"a": _plugin(tmp_path, "a", 2, 1, 3)}
    reg = _registry(a=(2, 1, 3))
    _, index = _index(reg, dirs)
    assert ag.count_mismatches(reg, index, dirs) == []


def test_drift_in_each_field_is_reported(tmp_path):
    dirs = {"a": _plugin(tmp_path, "a", 2, 1, 3)}
    reg = _registry(a=(1, 2, 4))
    _, index = _index(reg, dirs)
    problems = ag.count_mismatches(reg, index, dirs)
    assert len(problems) == 3
    assert "a: mcpTools is 4 in registry.json, repo has 3" in problems


def test_mcp_tools_not_compared_without_a_manifest(tmp_path):
    dirs = {"a": _plugin(tmp_path, "a", 1, 0, None)}
    reg = _registry(a=(1, 0, 99))
    _, index = _index(reg, dirs)
    assert ag.count_mismatches(reg, index, dirs) == []


def test_repos_without_a_checkout_are_not_compared(tmp_path):
    dirs = {"a": _plugin(tmp_path, "a", 1, 0, 1)}
    reg = _registry(a=(1, 0, 1), b=(5, 5, 5))
    _, index = _index(reg, dirs)
    assert ag.count_mismatches(reg, index, dirs) == []


def test_write_counts_fixes_only_checkable_fields(tmp_path):
    dirs = {"a": _plugin(tmp_path, "a", 2, 1, 3), "b": _plugin(tmp_path, "b", 4, 0, None)}
    reg = _registry(a=(0, 0, 0), b=(0, 0, 7))
    path, index = _index(reg, dirs)
    assert ag.write_counts(path, index, dirs) == 4
    written = {t["slug"]: t for t in json.loads(path.read_text(encoding="utf-8"))}
    assert (written["a"]["skills"], written["a"]["rules"], written["a"]["mcpTools"]) == (2, 1, 3)
    assert (written["b"]["skills"], written["b"]["mcpTools"]) == (4, 7), "no manifest: mcpTools untouched"


def test_scanner_finds_python_tools_with_nested_parentheses(tmp_path):
    root = _write(tmp_path, {"mcp-server/server.py": (
        "@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))\n"
        "def lookup_native(name: str): ...\n\n"
        "@mcp.tool(annotations=READ_ONLY)\nasync def list_events(): ...\n\n"
        "@mcp.tool\ndef bare(): ...\n\n"
        '@mcp.tool(name="explicit_name")\ndef ignored(): ...\n'
    )})
    assert ag.scan_source_tool_names(root) == ["bare", "explicit_name", "list_events", "lookup_native"]


def test_scanner_resolves_tool_names_held_in_constants(tmp_path):
    root = _write(tmp_path, {"src/tools/upload.ts": (
        'const TOOL = "steam_runUpload";\n'
        "export function register(server) {\n  server.registerTool(TOOL, { title: 'x' }, handler);\n}\n"
        "server.registerTool(\n  \"steam_literal\",\n  {}, h);\n"
        "server.registerTool(spec.name, {}, h);\n"
    )})
    assert ag.scan_source_tool_names(root) == ["steam_literal", "steam_runUpload"]


def test_scheduled_workflow_runs_the_count_check():
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "fleet-counts.yml").read_text(encoding="utf-8"))
    assert "schedule" in wf[True] or "schedule" in wf.get("on", {})
    assert wf["permissions"] == {}
    runs = " ".join(s.get("run") or "" for s in wf["jobs"]["check-counts"]["steps"])
    assert "--clone" in runs and "--check-counts" in runs and "$RUNNER_TEMP" in runs


def test_refresh_workflow_writes_counts_into_its_pr():
    """#321: count fixes land in catalog-refresh's bot PR."""
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "catalog-refresh.yml").read_text(encoding="utf-8"))
    runs = [s.get("run") or "" for s in wf["jobs"]["refresh"]["steps"]]
    rebuild = next(r for r in runs if "aggregate_search.py" in r)
    assert "--clone" in rebuild and "--write-counts" in rebuild
    sync_at = next(i for i, r in enumerate(runs) if "sync_from_registry.py" in r)
    assert runs.index(rebuild) < sync_at, "counts must be written before the sync regenerates README/CLAUDE.md"


# --- #306: exit codes of --check-counts, run as the workflow runs it ---

AGGREGATE = REPO_ROOT / "site-template" / "aggregate_search.py"


def _run_check(tmp_path, registry, *extra, env=None):
    import subprocess

    reg_path = tmp_path / "registry.json"
    reg_path.write_text(
        json.dumps([{**t, "name": t["slug"], "repo": f"o/{t['slug']}"} for t in registry]), encoding="utf-8"
    )
    summary = tmp_path / "summary.md"
    full_env = {**os.environ, "GITHUB_STEP_SUMMARY": str(summary), **(env or {})}
    result = subprocess.run(
        [sys.executable, str(AGGREGATE), "--registry", str(reg_path), "--out", str(tmp_path / "out" / "index.json"),
         "--check-counts", *extra],
        capture_output=True, text=True, encoding="utf-8", env=full_env,
    )
    return result, summary


def test_check_counts_exit_0_when_counts_match(tmp_path):
    repo = _plugin(tmp_path / "repos", "a", 2, 1, 3)
    result, _ = _run_check(tmp_path, _registry(a=(2, 1, 3)), "--repo-dir", str(repo))
    assert result.returncode == 0, result.stderr
    assert "compared 1 of 1" in result.stdout


def test_check_counts_exit_1_on_drift(tmp_path):
    repo = _plugin(tmp_path / "repos", "a", 2, 1, 3)
    result, _ = _run_check(tmp_path, _registry(a=(5, 1, 3)), "--repo-dir", str(repo))
    assert result.returncode == 1
    assert "::error::a: skills is 5 in registry.json, repo has 2" in result.stderr


def test_check_counts_exit_2_when_a_clone_fails(tmp_path):
    """One repo clones (from a local remote), one does not exist: the check
    is incomplete, which must not pass as green."""
    import shutil
    import subprocess

    git = shutil.which("git")
    if git is None:
        pytest.skip("git not installed")
    remote = _plugin(tmp_path / "remotes" / "o", "a.git", 1, 1, None)
    ident = ["-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false"]
    subprocess.run([git, "init", "-q", str(remote)], check=True)
    subprocess.run([git, "-C", str(remote), "add", "-A"], check=True)
    subprocess.run([git, "-C", str(remote), *ident, "commit", "-q", "-m", "x"], check=True)
    redirect = {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{(tmp_path / 'remotes').as_uri()}/.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/",
        "GIT_TERMINAL_PROMPT": "0",
    }
    result, summary = _run_check(tmp_path, _registry(a=(1, 1, 0), b=(1, 1, 0)), "--clone", env=redirect)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "compared 1 of 2" in result.stdout
    assert "::warning::could not check out o/b" in result.stderr
    assert "could not check out o/a" not in result.stderr
    assert "`o/b`" in summary.read_text(encoding="utf-8")
