"""#169: the catalog's tool rows are rendered once, by sync_from_registry.
The page script sorts and filters them in place and fetches nothing."""
from __future__ import annotations

import json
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
    assert "renderCards" not in js and "createElement('tr')" not in js, "rows are rendered only by sync"
    assert "renderStats" not in js and ".reduce(" not in js, "stats are computed only by sync"
    assert "Array.isArray(tool.npm)" not in js
    assert js.count("buildIndex(inlineIndex())") == 1


def _entry(**kw):
    e = {"name": "X", "slug": "x", "repo": "o/x", "type": "cursor-plugin", "description": "d",
         "homepage": "https://example.invalid/x/", "pagesType": "static", "skills": 1, "rules": 0,
         "mcpTools": 0, "topics": ["t"], "status": "active"}
    e.update(kw)
    return e


def test_detail_row_has_docs_repo_and_npm_links():
    html = sync.render_tool_rows([_entry(npm="@tmhs/x")])
    assert ">Docs</a>" in html and ">Repository</a>" in html
    assert 'href="https://www.npmjs.com/package/@tmhs/x"' in html


def test_docs_link_follows_the_readme_rule():
    assert ">Docs</a>" in sync.render_tool_rows([_entry()])
    assert ">Docs</a>" not in sync.render_tool_rows([_entry(pagesType="none")])
    assert ">Docs</a>" not in sync.render_tool_rows([_entry(homepage="")])


def test_one_row_and_one_detail_row_per_tool():
    html = sync.render_tool_rows([_entry(), _entry(slug="y", name="Y")])
    assert html.count('<tr class="row"') == 2 and html.count('<tr class="detail"') == 2
    assert 'aria-controls="detail-y"' in html and 'id="detail-y"' in html


def test_detail_lists_link_to_fleet_site_rows():
    """#323: a name links to its row on a fleet site; without an anchor it
    stays plain text."""
    index = [{"slug": "x", "homepage": "https://example.invalid/x/", "skills": ["Alpha", "Beta"],
              "rules": [], "mcpTools": [], "anchors": {"skills": ["skill-alpha"], "rules": [], "mcpTools": []}}]
    html = sync.render_tool_rows([_entry()], index)
    assert 'href="https://example.invalid/x/#skill-alpha"' in html
    assert "<li>Beta</li>" in html
    assert "<h3>Skills (2)</h3>" in html


def test_detail_list_is_capped():
    index = [{"slug": "x", "skills": [f"S{i}" for i in range(15)], "rules": [], "mcpTools": []}]
    html = sync.render_tool_rows([_entry()], index)
    assert html.count("<li>S") == sync.DETAIL_LIST_LIMIT and "+5 more" in html


def test_install_steps_are_derived_from_the_registry():
    """No install field: npm MCP servers get an npx config, plugins a clone
    into ~/.cursor/plugins plus the config of an npm companion, anything
    else a clone."""
    server = sync.install_steps(_entry(type="mcp-server", npm="@tmhs/x-mcp"))
    assert len(server) == 1
    config = json.loads(server[0][1])
    assert config == {"mcpServers": {"x-mcp": {"command": "npx", "args": ["-y", "@tmhs/x-mcp"]}}}

    plugin = sync.install_steps(_entry())
    assert [t for _l, t in plugin] == ["git clone https://github.com/o/x.git ~/.cursor/plugins/x"]

    companion = sync.install_steps(_entry(npm="@tmhs/x-mcp"))
    assert companion[0][1].startswith("git clone ") and json.loads(companion[1][1])["mcpServers"]

    bare = sync.install_steps(_entry(type="mcp-server"))
    assert [t for _l, t in bare] == ["git clone https://github.com/o/x.git"]


def test_install_text_is_escaped_in_the_page():
    html = sync.render_tool_rows([_entry(type="mcp-server", npm="@tmhs/x")])
    assert "&quot;mcpServers&quot;" in html and 'data-copy-slug="x"' in html
