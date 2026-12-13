"""#184: the required "Validate docs site" job checks the page's structure,
not only that docs/index.html exists."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from scripts import check_docs_site as cds
from tests.conftest import REPO_ROOT


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "site"
    shutil.copytree(REPO_ROOT / "docs", root / "docs")
    shutil.copytree(REPO_ROOT / "assets", root / "assets")
    return root


def _edit(root: Path, old: str, new: str) -> None:
    path = root / "docs" / "index.html"
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_real_site_passes():
    assert cds.check(REPO_ROOT, require_node=shutil.which("node") is not None) == []


@pytest.mark.parametrize("old,new,needle", [
    ('<link rel="canonical"', '<script src="https://cdn.example.invalid/x.js"></script><link rel="canonical"', "another origin"),
    ('<link rel="canonical"', '<link rel="stylesheet" href="//cdn.example.invalid/x.css" /><link rel="canonical"', "another origin"),
    ('id="toolSearch"', 'id="toolSearchX"', 'id="toolSearch"'),
    ('<script id="search-index" type="application/json">', '<script id="search-index" type="application/json">{', "not valid JSON"),
    ('<tr class="row"', '<tr class="row-x"', "tool rows"),
    ('<tr class="detail"', '<tr class="detail-x"', "detail rows"),
])
def test_structural_faults_are_caught(tmp_path, old, new, needle):
    root = _copy(tmp_path)
    _edit(root, old, new)
    errors = cds.check(root)
    assert any(needle in e for e in errors), errors


def test_canonical_link_to_own_site_is_not_external():
    page = cds._Page()
    page.feed('<link rel="canonical" href="https://example.invalid/" /><a href="https://x.invalid/">x</a>')
    assert page.external == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_inline_script_syntax_error_is_caught(tmp_path):
    root = _copy(tmp_path)
    _edit(root, "/* Toast */", "/* Toast */ function (")
    assert any("not valid JavaScript" in e for e in cds.check(root, require_node=True))


def test_page_references_assets():
    page = cds._Page()
    page.feed((REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8"))
    assert {"assets/favicon-32.png", "assets/logo.png"} <= set(page.assets)


@pytest.mark.parametrize("asset", ["favicon-32.png", "logo.png"])
def test_missing_referenced_asset_is_caught(tmp_path, asset):
    """#288: pages.yml copies assets/ at deploy; a renamed or removed asset
    must fail the check instead of shipping a broken image."""
    root = _copy(tmp_path)
    assert cds.check(root) == []
    (root / "assets" / asset).unlink()
    errors = cds.check(root)
    assert f"docs/index.html references assets/{asset}, which is not in the repo's assets/" in errors


def test_missing_page_and_files(tmp_path):
    assert cds.check(tmp_path) == ["docs/index.html is missing"]
    root = _copy(tmp_path)
    (root / "docs" / "sitemap.xml").unlink()
    assert "docs/sitemap.xml is missing" in cds.check(root)
