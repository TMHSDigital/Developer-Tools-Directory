"""#259: every folder that ships the bundled fonts also ships their SIL OFL
license texts (build_site.py copies the fonts folder whole, so fleet
sites receive them too)."""
from __future__ import annotations

import pytest

from tests.conftest import REPO_ROOT

FONT_LICENSES = {
    "inter": ("OFL-Inter.txt", "The Inter Project Authors"),
    "jetbrains-mono": ("OFL-JetBrainsMono.txt", "The JetBrains Mono Project Authors"),
}


def _font_dirs():
    return sorted({p.parent for p in REPO_ROOT.rglob("*.woff2")
                   if ".git" not in p.parts and ".claude-reports" not in p.parts})


@pytest.mark.parametrize("folder", _font_dirs(), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_fonts_travel_with_their_license(folder):
    for font in folder.glob("*.woff2"):
        family = next(k for k in FONT_LICENSES if font.name.startswith(k))
        name, holder = FONT_LICENSES[family]
        text = (folder / name).read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE Version 1.1" in text and holder in text

