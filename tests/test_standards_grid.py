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
