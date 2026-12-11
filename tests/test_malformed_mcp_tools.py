"""#267: one malformed mcp-tools.json must not abort the fleet-wide search
refresh, the count check, or register_tool."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import aggregate_search  # noqa: E402

from scripts import register_tool  # noqa: E402


def _registry(tmp_path: Path) -> Path:
    path = tmp_path / "registry.json"
    path.write_text(json.dumps([
        {"name": "Bad", "slug": "bad", "repo": "o/bad", "description": "d", "type": "mcp-server",
         "topics": [], "homepage": "", "skills": 0, "rules": 0, "mcpTools": 3},
        {"name": "Good", "slug": "good", "repo": "o/good", "description": "d", "type": "mcp-server",
         "topics": [], "homepage": "", "skills": 0, "rules": 0, "mcpTools": 1},
    ]), encoding="utf-8")
    return path


def _repos(tmp_path: Path) -> dict[str, Path]:
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "mcp-tools.json").write_text("[not json", encoding="utf-8")
    good = tmp_path / "good"
    good.mkdir()
    (good / "mcp-tools.json").write_text('[{"name": "only_tool"}]', encoding="utf-8")
    return {"bad": bad, "good": good}


def test_refresh_continues_and_keeps_prior_names(tmp_path, capsys):
    repos = _repos(tmp_path)
    existing = {"bad": {"slug": "bad", "skills": [], "rules": [], "mcpTools": ["a", "b", "c"]}}
    index = {e["slug"]: e for e in aggregate_search.build_index(_registry(tmp_path), repos, existing)}
    assert index["bad"]["mcpTools"] == ["a", "b", "c"]
    assert index["good"]["mcpTools"] == ["only_tool"]
    err = capsys.readouterr().err
    assert err.count("is not valid JSON") == 1


def test_count_check_skips_the_unreadable_manifest(tmp_path):
    repos = _repos(tmp_path)
    registry = json.loads(_registry(tmp_path).read_text(encoding="utf-8"))
    index = aggregate_search.build_index(_registry(tmp_path), repos, {})
    problems = aggregate_search.count_mismatches(registry, index, repos)
    assert not any("bad: mcpTools" in p for p in problems)


@pytest.mark.parametrize(
    "payload",
    ['[{"name": "a"}, {"description": "no name"}]', '["a", "b"]', '[{"name": ""}]'],
    ids=["entry-without-name", "bare-strings", "empty-name"],
)
def test_wrong_entry_shape_keeps_prior_names(tmp_path, capsys, payload):
    """#273: valid JSON whose entries are not named objects is skipped like
    invalid JSON instead of raising KeyError/TypeError for the whole fleet."""
    repos = _repos(tmp_path)
    (repos["bad"] / "mcp-tools.json").write_text(payload, encoding="utf-8")
    existing = {"bad": {"slug": "bad", "skills": [], "rules": [], "mcpTools": ["a", "b", "c"]}}
    registry_path = _registry(tmp_path)
    index = aggregate_search.build_index(registry_path, repos, existing)
    by_slug = {e["slug"]: e for e in index}
    assert by_slug["bad"]["mcpTools"] == ["a", "b", "c"]
    assert by_slug["good"]["mcpTools"] == ["only_tool"]
    assert capsys.readouterr().err.count("not an object with a name") == 1
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    problems = aggregate_search.count_mismatches(registry, index, repos)
    assert not any("bad: mcpTools" in p for p in problems)


def test_register_tool_falls_back_to_the_source_scan(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "mcp-tools.json").write_text("{broken", encoding="utf-8")
    (repo / "src" / "s.ts").write_text('server.registerTool("x_tool", {}, async () => ({}));\n', encoding="utf-8")
    assert register_tool.count_content(repo)["mcpTools"] == 1
