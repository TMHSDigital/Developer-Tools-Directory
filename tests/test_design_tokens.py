"""Enforce that the design tokens stay reconciled with their surfaces
(finding C2).

site-template/editorial-tokens.css is the one source of the Editorial tokens
(light and dark). The tool-site template embeds it with a Jinja include; the
catalog (docs/index.html) is a static, build-less file, so
scripts/sync_from_registry.py copies the file into it between the
editorial-tokens markers. Their values are pinned here.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EDITORIAL = REPO_ROOT / "site-template" / "editorial-tokens.css"
TEMPLATE = REPO_ROOT / "site-template" / "template.html.j2"
CATALOG = REPO_ROOT / "docs" / "index.html"


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s)


def test_template_includes_editorial_tokens():
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "{% include 'editorial-tokens.css' %}" in template, (
        "template.html.j2 must embed the Editorial tokens via a Jinja include"
    )
    # No second hand-written palette in the template itself.
    assert "--bg:" not in template and "--fg:" not in template


def _block(text: str, selector: str) -> dict[str, str]:
    m = re.search(re.escape(selector) + r"\s*\{(.*?)\}", text, re.DOTALL)
    assert m, f"editorial-tokens.css has no {selector} block"
    return {n: v.strip() for n, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", m.group(1))}


def test_editorial_tokens_match_the_approved_look():
    text = EDITORIAL.read_text(encoding="utf-8")
    light = _block(text, ":root")
    dark = _block(text, '[data-theme="dark"]')
    assert light["--bg"] == "#ffffff" and light["--fg"] == "#111111"
    assert light["--acc"] == "#d1361f" and dark["--acc"] == "#ff5a3c"
    assert dark["--bg"] == "#111111" and dark["--fg"] == "#f2f2ee"
    assert light["--serif"].startswith("Georgia")
    assert light["--sans"].startswith("Inter") and light["--mono"].startswith('"JetBrains Mono"')
    colors = ("--bg", "--fg", "--mut", "--line", "--soft", "--acc", "--accbg")
    assert all(c in dark for c in colors), "dark theme must set every color token"
    # The no-script OS fallback repeats the dark palette exactly.
    fallback = _block(text, "html:not([data-theme])")
    assert fallback == dark


def test_catalog_mirrors_tokens():
    """The catalog carries the token file verbatim, so there is one source."""
    catalog = CATALOG.read_text(encoding="utf-8")
    start, end = "/* editorial-tokens:start */", "/* editorial-tokens:end */"
    assert start in catalog and end in catalog, "docs/index.html has no editorial-tokens markers"
    block = catalog.split(start, 1)[1].split(end, 1)[0]
    assert _strip_ws(block) == _strip_ws(EDITORIAL.read_text(encoding="utf-8")), (
        "docs/index.html tokens are out of sync with site-template/editorial-tokens.css; "
        "run python scripts/sync_from_registry.py"
    )
    # No second palette hand-written elsewhere in the catalog.
    outside = catalog.replace(block, "")
    assert "--bg:" not in outside and "--acc:" not in outside


def test_old_shared_tokens_are_gone():
    assert not (REPO_ROOT / "site-template" / "tokens.css").exists()
