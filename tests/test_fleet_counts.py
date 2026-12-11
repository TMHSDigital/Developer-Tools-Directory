"""#159: registry counts are checked against real checkouts, and the MCP-tool
source scanner finds tools it used to miss."""
from __future__ import annotations

import json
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
