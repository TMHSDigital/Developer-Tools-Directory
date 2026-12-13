"""The fleet site template in the Editorial look: install first and open,
dense rows instead of a hero with counters, guarded theme storage (#172),
no unsized hero image (#191), and the site.json accent limited to links."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

SITE_TEMPLATE = REPO_ROOT / "site-template"
TEMPLATE = SITE_TEMPLATE / "template.html.j2"
sys.path.insert(0, str(SITE_TEMPLATE))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build(tmp_path: Path, **site_extra) -> str:
    pytest.importorskip("jinja2")
    repo = tmp_path / "plugin"
    site = {
        "links": {"github": "https://github.com/TMHSDigital/Sample"},
        "installSteps": ["Run <code>npm install -g @tmhs/sample</code>"],
        "quickStart": {"command": "npx -y @tmhs/sample"},
        "compatibility": {"cursor": "0.49+", "os": ["Windows", "Linux"]},
        "relatedTools": [{"name": "Other", "url": "https://example.org/", "description": "d"}],
    }
    site.update(site_extra)
    _write(repo / "site.json", json.dumps(site))
    _write(
        repo / ".cursor-plugin" / "plugin.json",
        json.dumps({"displayName": "Sample", "description": "Does things", "version": "1.0.0", "logo": "assets/logo.png"}),
    )
    _write(repo / "skills" / "a" / "SKILL.md", "---\nname: Alpha\ndescription: x\n---\n")
    _write(repo / "skills" / "b" / "SKILL.md", "---\nname: Beta\ndescription: y\n---\n")
    _write(repo / "rules" / "r.mdc", "---\ndescription: Rule\n---\nBody\n")
    _write(repo / "mcp-tools.json", json.dumps([{"name": "t", "description": "d"}]))
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(SITE_TEMPLATE / "build_site.py"), "--repo-root", str(repo), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return (out / "index.html").read_text(encoding="utf-8")


def test_layout_is_editorial(tmp_path: Path):
    html = _build(tmp_path)
    body = html[html.index("<body>"):]
    # Install is the first section and is not collapsed behind <details>.
    sections = re.findall(r'<section class="section" id="([\w-]+)"', body)
    assert sections == ["install", "skills", "rules", "mcp-tools", "related"]
    install = body[body.index('id="install"'):body.index('id="skills"')]
    assert "<details" not in install
    assert 'id="quickStartCopy"' in install
    # Counts in one plain sentence, no animated counters.
    assert "2 skills, 1 rule and 1 MCP tool." in body
    assert "data-target" not in html and "IntersectionObserver" not in html
    # No gradient title, glowing logo, or pills.
    assert "gradient" not in html and "background-clip" not in html
    assert "box-shadow: 0" not in html
    assert "<img" not in body
    assert "compat-pill" not in html and "badge" not in html
    assert "Works with Cursor 0.49+; Windows, Linux." in body
    # Serif title on the Editorial tokens.
    assert "font-family: var(--serif)" in html
    assert 'href="https://example.org/">Other</a>' in body


def test_sections_and_anchors_keep_their_ids(tmp_path: Path):
    html = _build(tmp_path)
    for href in ("#install", "#skills", "#rules", "#mcp-tools", "#related"):
        assert f'href="{href}"' in html
    assert '<details class="skill-row" id="skill-alpha">' in html
    assert '<tr id="rule-r">' in html
    assert '<tr data-tool id="tool-t">' in html


@pytest.mark.parametrize(
    ("accent", "expected"),
    [
        ("#0db7ed", "--link: #0db7ed;"),
        ("red; } body { display: none", "--link: var(--acc);"),
        (None, "--link: var(--acc);"),
    ],
)
def test_accent_tints_links_only(tmp_path: Path, accent, expected):
    extra = {"accent": accent} if accent else {}
    html = _build(tmp_path, **extra)
    assert expected in html
    assert "display: none" not in html.split("</style>")[0].split("--link:")[1].split(";")[0]
    if accent and accent.startswith("#"):
        assert html.count(accent) == 1, "the accent is used for the link tint only"


def test_link_accent_accepts_hex_only():
    import build_site

    assert build_site.link_accent({"accent": "#abc"}) == "#abc"
    assert build_site.link_accent({"accent": " #A1B2C3 "}) == "#A1B2C3"
    for bad in ("blue", "#12", "#1234567", "url(x)", 3, None):
        assert build_site.link_accent({"accent": bad}) is None
    assert build_site.link_accent({}) is None


def test_every_storage_call_is_guarded():
    """#172: blocked storage throws on access; every call sits in a try."""
    text = TEMPLATE.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if "localStorage" in ln]
    assert lines
    for ln in lines:
        assert "try {" in ln, ln


def test_theme_bootstrap_survives_blocked_storage(tmp_path: Path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    html = _build(tmp_path)
    head = html[:html.index("</head>")]
    boot = head[head.index("<script>") + len("<script>"):head.index("</script>")]
    program = """
var attrs = {};
var window = {
  matchMedia: function () { return { matches: true }; }
};
Object.defineProperty(window, 'localStorage', { get: function () { throw new Error('blocked'); } });
var document = { documentElement: { setAttribute: function (k, v) { attrs[k] = v; } } };
""" + boot + "\nconsole.log(attrs['data-theme']);"
    result = subprocess.run([node, "-e", program], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "dark"


def test_no_html_sinks_or_remote_resources(tmp_path: Path):
    html = _build(tmp_path)
    assert "innerHTML" not in html and "eval(" not in html and "DOMParser" not in html
    assert "fonts.googleapis" not in html and "cdn" not in html.lower()


def test_setup_prompt_example_uses_small_assets():
    """#191: the example favicon and og image are small files, not the logo."""
    prompt = (SITE_TEMPLATE / "SETUP-PROMPT.md").read_text(encoding="utf-8")
    example = prompt[prompt.index("### Example site.json"):]
    example = example[:example.index("```", example.index("```json") + 7)]
    assert '"favicon": "assets/logo.png"' not in example
    assert '"ogImage": "assets/logo.png"' not in example
    assert "favicon-32.png" in example
