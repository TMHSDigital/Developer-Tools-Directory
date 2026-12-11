"""#169: the catalog cards are rendered once, by sync_from_registry. The
page script filters them in place and fetches nothing."""
from __future__ import annotations

from html.parser import HTMLParser

from scripts import sync_from_registry as sync
from tests.conftest import REPO_ROOT


class _InlineScripts(HTMLParser):
    """Collects the bodies of attribute-less <script> elements (the page
    code; the JSON data blocks carry id and type attributes)."""

    def __init__(self) -> None:
        super().__init__()
        self.bodies: list[str] = []
        self._inside = False

    def handle_starttag(self, tag, attrs):
        self._inside = tag == "script" and not attrs
        if self._inside:
            self.bodies.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.bodies[-1] += data


def _inline_scripts() -> str:
    parser = _InlineScripts()
    parser.feed((REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8"))
    assert parser.bodies, "no inline page script found"
    return "\n".join(parser.bodies)


def test_page_script_does_not_fetch_or_rebuild():
    js = _inline_scripts()
    assert "fetch(" not in js, "registry and search index are inline; no second load"
    assert "renderCards" not in js and "'tool-card'" not in js, "cards are rendered only by sync"
    assert "renderStats" not in js and ".reduce(" not in js, "stats are computed only by sync"
    assert "Array.isArray(tool.npm)" not in js
    assert js.count("buildIndex(inlineIndex())") == 1


def _entry(**kw):
    e = {"name": "X", "slug": "x", "repo": "o/x", "type": "cursor-plugin", "description": "d",
         "homepage": "https://example.invalid/x/", "pagesType": "static", "skills": 1, "rules": 0,
         "mcpTools": 0, "topics": ["t"], "status": "active"}
    e.update(kw)
    return e


def test_cards_have_link_icons():
    html = sync.render_static_cards([_entry(npm="@tmhs/x")])
    assert html.count('<a class="card-link"') == 3
    assert html.count('<span aria-hidden="true"><svg') == 3


def test_docs_link_follows_the_readme_rule():
    assert ">Docs</a>" in sync.render_static_cards([_entry()])
    assert ">Docs</a>" not in sync.render_static_cards([_entry(pagesType="none")])
    assert ">Docs</a>" not in sync.render_static_cards([_entry(homepage="")])
