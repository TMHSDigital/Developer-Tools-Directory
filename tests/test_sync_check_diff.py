"""#194: the sync check shows what drifted, briefly, not only the file name."""
from __future__ import annotations

import json
import shutil

from scripts import sync_from_registry as sync
from tests.conftest import REPO_ROOT


def test_excerpt_clips_long_lines_around_the_change():
    old = "x" * 5000 + "OLD" + "y" * 5000
    new = "x" * 5000 + "NEW" + "y" * 5000
    out = sync.drift_excerpt(old, new, "f")
    lines = out.splitlines()
    assert lines[0].strip() == "@@ f line 1 @@"
    assert "OLD" in lines[1] and "NEW" in lines[2]
    assert all(len(line) < sync.DIFF_MAX_WIDTH + 20 for line in lines)


def test_excerpt_is_capped():
    old = "\n".join(f"a{i}" for i in range(500))
    new = "\n".join(f"b{i}" for i in range(500))
    lines = sync.drift_excerpt(old, new, "f").splitlines()
    assert len(lines) <= sync.DIFF_MAX_LINES + 1 and lines[-1].strip() == "... (diff truncated)"


def test_check_prints_the_change(tmp_path, capsys):
    root = tmp_path / "catalog"
    root.mkdir()
    for rel in ("README.md", "CLAUDE.md", "VERSION"):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    shutil.copytree(REPO_ROOT / "docs", root / "docs")
    shutil.copytree(REPO_ROOT / "standards", root / "standards")
    registry = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
    registry[0]["skills"] += 1000
    (root / "registry.json").write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    assert sync.sync_all(root, check=True) is True
    err = capsys.readouterr().err
    assert "DRIFT: README.md" in err and "@@ README.md line" in err
    assert f"| {registry[0]['skills']} |" in err
    assert "Fix: run python scripts/sync_from_registry.py" in err
