"""Enforce that the design tokens stay reconciled with their surfaces
(finding C2).

site-template/tokens.css holds the catalog's shared tokens; the catalog
(docs/index.html) is a static, build-less file and so mirrors the same
declarations in its inline :root. site-template/editorial-tokens.css holds the
Editorial tokens (light and dark) that the tool-site template embeds with a
Jinja include; their values are pinned here.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOKENS = REPO_ROOT / "site-template" / "tokens.css"
EDITORIAL = REPO_ROOT / "site-template" / "editorial-tokens.css"
TEMPLATE = REPO_ROOT / "site-template" / "template.html.j2"
CATALOG = REPO_ROOT / "docs" / "index.html"


def _token_pairs() -> dict[str, str]:
    text = TOKENS.read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\}", text, re.DOTALL)
    assert root, "tokens.css has no :root block"
    return {
        name: value.strip()
        for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", root.group(1))
    }


def _strip_ws(s: str) -> str:
    return re.sub(r"\s+", "", s)


def test_tokens_file_has_expected_shared_tokens():
    pairs = _token_pairs()
    for expected in ("--text-muted", "--radius", "--hero-h1", "--stat-size", "--link-hover"):
        assert expected in pairs, f"tokens.css is missing {expected}"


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
    catalog = _strip_ws(CATALOG.read_text(encoding="utf-8"))
    missing = []
    for name, value in _token_pairs().items():
        decl = _strip_ws(f"{name}:{value};")
        if decl not in catalog:
            missing.append(f"{name}: {value}")
    assert not missing, (
        "docs/index.html :root is out of sync with tokens.css for: "
        + ", ".join(missing)
    )
