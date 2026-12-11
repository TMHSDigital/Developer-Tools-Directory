"""#186: the standards grid escapes titles and descriptions taken from an
unmapped standard's Markdown, and reads them from the synced root."""
from __future__ import annotations

import shutil

from scripts import sync_from_registry as sync
from tests.conftest import REPO_ROOT


def test_unmapped_standard_is_escaped(tmp_path):
    (tmp_path / "zz-new.md").write_text(
        "# Tags & <script>alert(1)</script>\n\nUses </div> and <b>bold</b> text.\n", encoding="utf-8")
    grid = sync.render_standards_grid(["zz-new"], tmp_path)
    assert "<script>" not in grid and "</div>" not in grid and "<b>" not in grid
    assert "Tags &amp; &lt;script&gt;" in grid and "&lt;/div&gt;" in grid


def test_sync_reads_titles_from_the_synced_root(tmp_path):
    root = tmp_path / "catalog"
    root.mkdir()
    for rel in ("registry.json", "README.md", "CLAUDE.md", "VERSION"):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    shutil.copytree(REPO_ROOT / "docs", root / "docs")
    shutil.copytree(REPO_ROOT / "standards", root / "standards")
    (root / "standards" / "zz-new.md").write_text("# Brand <New> Standard\n\nFirst paragraph.\n", encoding="utf-8")
    sync.sync_all(root)
    page = (root / "docs" / "index.html").read_text(encoding="utf-8")
    assert "<h3>Brand &lt;New&gt; Standard</h3><p>First paragraph.</p>" in page
    # The grid replacement stayed inside its container: a second sync is a no-op.
    assert sync.sync_all(root, check=True) is False


def test_every_standard_is_listed_in_the_readme():
    """#192: the grid follows standards/README.md's Quick Reference, so a new
    standard needs a row there (otherwise it falls back to its H1)."""
    listed = {slug for slug, _t, _s in sync.standards_index()}
    assert set(sync.list_standards()) <= listed


def test_grid_uses_readme_order_titles_and_summaries(tmp_path):
    (tmp_path / "README.md").write_text(
        "| Standard | Summary |\n| --- | --- |\n"
        "| [Beta Thing](b.md) | Uses `code` here |\n| [Alpha](a.md) | First |\n", encoding="utf-8")
    for slug in ("a", "b", "c"):
        (tmp_path / f"{slug}.md").write_text(f"# Heading {slug}\n\nPara {slug}.\n", encoding="utf-8")
    grid = sync.render_standards_grid(["a", "b", "c"], tmp_path)
    titles = [line.split("<h3>")[1].split("</h3>")[0] for line in grid.splitlines() if "<h3>" in line]
    assert titles == ["Beta Thing", "Alpha", "Heading c"]
    assert "<p>Uses code here</p>" in grid
