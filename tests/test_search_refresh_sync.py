"""#170: a search-index refresh leaves the sync check clean, and the
aggregate refresh and the sync share one search-index builder."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from scripts import sync_from_registry as sync
from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import aggregate_search  # noqa: E402


def _catalog_copy(tmp_path: Path) -> Path:
    root = tmp_path / "catalog"
    root.mkdir()
    for rel in ("registry.json", "README.md", "CLAUDE.md", "VERSION"):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    shutil.copytree(REPO_ROOT / "docs", root / "docs")
    shutil.copytree(REPO_ROOT / "standards", root / "standards")
    return root


def test_refresh_leaves_the_sync_check_clean(tmp_path):
    root = _catalog_copy(tmp_path)
    assert sync.sync_all(root, check=True) is False, "copy starts clean"

    # A local checkout of one tool with a skill the index does not know yet.
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    slug = registry[0]["slug"]
    tool = tmp_path / "tools" / slug
    (tool / "skills" / "brand-new-skill").mkdir(parents=True)
    (tool / "skills" / "brand-new-skill" / "SKILL.md").write_text(
        "---\nname: brand-new-skill\ndescription: x\n---\n", encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "site-template" / "aggregate_search.py"),
         "--registry", str(root / "registry.json"),
         "--out", str(root / "docs" / "search-index.json"),
         "--repo-dir", str(tool)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    index = json.loads((root / "docs" / "search-index.json").read_text(encoding="utf-8"))
    assert any("Brand New Skill" in n or "brand-new-skill" in n.lower()
               for e in index if e["slug"] == slug for n in e["skills"])
    assert sync.sync_all(root, check=True) is False, "refresh must not leave docs/index.html drifting"


def test_one_builder_handles_null_npm_like_the_sync(tmp_path):
    registry = [{
        "name": "X", "slug": "x", "repo": "o/x", "description": "d", "type": "mcp-server",
        "topics": ["t"], "npm": None, "homepage": "https://example.invalid/",
    }]
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    assert aggregate_search.build_index(path, {}) == sync.build_search_index(registry, {})
    assert aggregate_search.build_index(path, {})[0]["npm"] == ""


def test_refresh_to_another_path_does_not_touch_the_catalog(tmp_path):
    root = _catalog_copy(tmp_path)
    before = (root / "docs" / "index.html").read_bytes()
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "site-template" / "aggregate_search.py"),
         "--registry", str(root / "registry.json"), "--out", str(tmp_path / "elsewhere.json")],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert (root / "docs" / "index.html").read_bytes() == before
