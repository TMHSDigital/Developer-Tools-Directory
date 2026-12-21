"""Unit tests for scripts/sync_from_registry.py against a minimal catalog
in a temp directory, so edge cases are exercised without touching the real
README, CLAUDE.md or docs site."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from scripts import sync_from_registry as sync


def _entry(**overrides) -> dict:
    entry = {
        "name": "Sample Tools",
        "repo": "TMHSDigital/Sample-Tools",
        "slug": "sample-tools",
        "description": "Sample description",
        "type": "cursor-plugin",
        "homepage": "https://tmhsdigital.github.io/Sample-Tools/",
        "skills": 2,
        "rules": 1,
        "mcpTools": 3,
        "extras": {},
        "topics": ["sample"],
        "status": "active",
        "language": "TypeScript",
        "license": "CC-BY-NC-ND-4.0",
        "pagesType": "static",
        "hasCI": True,
    }
    entry.update(overrides)
    return entry


README = """# Catalog

<!-- registry:stats:start -->
<!-- registry:stats:end -->

<!-- registry:tools:start -->
<!-- registry:tools:end -->

<!-- registry:descriptions:start -->
<!-- registry:descriptions:end -->
"""

CLAUDE = """# CLAUDE

<!-- registry:tools:start -->
<!-- registry:tools:end -->

<!-- registry:stats:start -->
<!-- registry:stats:end -->
"""

INDEX = """<!doctype html>
<html><body>
<script id="registry-data" type="application/json">
[]
</script>
</body></html>
"""

INDEX_WITH_SEARCH = """<!doctype html>
<html><body>
<script id="registry-data" type="application/json">
[]
</script>
<script id="search-index" type="application/json">
[]
</script>
</body></html>
"""


@pytest.fixture
def catalog(tmp_path: Path):
    def make(entries: list[dict]) -> Path:
        (tmp_path / "docs").mkdir(exist_ok=True)
        (tmp_path / "registry.json").write_text(json.dumps(entries), encoding="utf-8")
        (tmp_path / "README.md").write_text(README, encoding="utf-8")
        (tmp_path / "CLAUDE.md").write_text(CLAUDE, encoding="utf-8")
        (tmp_path / "docs" / "index.html").write_text(INDEX, encoding="utf-8")
        return tmp_path

    return make


def _embedded(root: Path) -> list[dict]:
    html = (root / "docs" / "index.html").read_text(encoding="utf-8")
    start = html.index('type="application/json">') + len('type="application/json">')
    end = html.index("</script>", start)
    return json.loads(html[start:end])


def test_corrupt_search_index_fails_loudly(catalog, monkeypatch):
    root = catalog([_entry()])
    (root / "docs" / "index.html").write_text(INDEX_WITH_SEARCH, encoding="utf-8")
    search_path = root / "docs" / "search-index.json"
    corrupt = "[{\"slug\": \"sample-tools\",\n"
    search_path.write_text(corrupt, encoding="utf-8")
    monkeypatch.setattr(sync, "REPO_ROOT", root)
    monkeypatch.setattr(sync, "REGISTRY_PATH", root / "registry.json")
    monkeypatch.setattr(sys, "argv", ["sync_from_registry.py"])

    with pytest.raises(SystemExit) as excinfo:
        sync.main()

    assert excinfo.value.code != 0
    error = str(excinfo.value)
    assert "Cannot parse existing search index" in error
    assert str(search_path) in error
    assert search_path.read_text(encoding="utf-8") == corrupt


def test_search_arrays_survive_sync(catalog):
    root = catalog([_entry(description="Updated description")])
    (root / "docs" / "index.html").write_text(INDEX_WITH_SEARCH, encoding="utf-8")
    existing = [{
        "name": "Sample Tools",
        "slug": "sample-tools",
        "skills": ["Preserved Skill"],
        "rules": ["Preserved Rule"],
        "mcpTools": ["preserved_tool"],
    }]
    (root / "docs" / "search-index.json").write_text(
        json.dumps(existing), encoding="utf-8"
    )

    sync.sync_all(root=root)

    result = json.loads((root / "docs" / "search-index.json").read_text())
    assert result[0]["description"] == "Updated description"
    assert result[0]["skills"] == ["Preserved Skill"]
    assert result[0]["rules"] == ["Preserved Rule"]
    assert result[0]["mcpTools"] == ["preserved_tool"]


def test_new_search_entry_gets_empty_arrays(catalog):
    root = catalog([
        _entry(),
        _entry(name="Other", repo="TMHSDigital/Other", slug="other"),
    ])
    (root / "docs" / "index.html").write_text(INDEX_WITH_SEARCH, encoding="utf-8")
    (root / "docs" / "search-index.json").write_text(json.dumps([{
        "name": "Sample Tools",
        "slug": "sample-tools",
        "skills": ["Existing Skill"],
        "rules": [],
        "mcpTools": [],
    }]), encoding="utf-8")

    sync.sync_all(root=root)

    result = json.loads((root / "docs" / "search-index.json").read_text())
    other = next(entry for entry in result if entry["slug"] == "other")
    assert other["skills"] == []
    assert other["rules"] == []
    assert other["mcpTools"] == []


def test_removed_search_entry_is_not_kept(catalog):
    root = catalog([_entry()])
    (root / "docs" / "index.html").write_text(INDEX_WITH_SEARCH, encoding="utf-8")
    (root / "docs" / "search-index.json").write_text(json.dumps([
        {"name": "Sample Tools", "slug": "sample-tools", "skills": [], "rules": [], "mcpTools": []},
        {"name": "Removed", "slug": "removed", "skills": ["Stale"], "rules": [], "mcpTools": []},
    ]), encoding="utf-8")

    sync.sync_all(root=root)

    result = json.loads((root / "docs" / "search-index.json").read_text())
    assert [entry["slug"] for entry in result] == ["sample-tools"]


def test_write_then_check_is_clean(catalog):
    root = catalog([_entry()])
    assert sync.sync_all(root=root, check=False) is True
    assert sync.sync_all(root=root, check=True) is False
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "Sample Tools" in readme
    assert "2 skills" in readme


def test_check_detects_drift(catalog):
    root = catalog([_entry()])
    sync.sync_all(root=root, check=False)
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    registry[0]["skills"] = 9
    (root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
    assert sync.sync_all(root=root, check=True) is True


def test_backslashes_in_registry_text_stay_literal(catalog):
    desc = "Paths like C:\\dev\\x and group refs \\1 stay literal"  # path-scan: allow (hostile input)
    root = catalog([_entry(description=desc)])
    sync.sync_all(root=root, check=False)
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert desc in readme
    assert sync.sync_all(root=root, check=True) is False


def test_script_breakout_is_escaped(catalog):
    hostile = "x </script><img src=x> & <!-- y"
    root = catalog([_entry(description=hostile)])
    sync.sync_all(root=root, check=False)
    html = (root / "docs" / "index.html").read_text(encoding="utf-8")
    assert "</script><img" not in html
    assert "<!-- y" not in html
    assert _embedded(root)[0]["description"] == hostile
    # And the next run still finds and rewrites the block cleanly.
    assert sync.sync_all(root=root, check=True) is False


def test_script_safe_json_round_trips():
    data = {"a": "</script>", "b": "&amp;", "c": "<!--"}
    out = sync.script_safe_json(data)
    assert "<" not in out and ">" not in out and "&" not in out
    assert json.loads(out) == data


def test_missing_markers_fail_loudly(catalog):
    root = catalog([_entry()])
    (root / "README.md").write_text("# no markers\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        sync.sync_all(root=root, check=True)


def test_writes_lf_only(catalog):
    root = catalog([_entry()])
    sync.sync_all(root=root, check=False)
    for name in ("README.md", "CLAUDE.md", "docs/index.html"):
        assert b"\r\n" not in (root / name).read_bytes()


INDEX_WITH_MARKERS = """<!doctype html>
<html><body>
<p><span id="stat-repos">0</span> tools</p>
<nav id="stacks">
<!-- registry:stacks:start -->
<!-- registry:stacks:end -->
</nav>
<table><tbody id="toolRows">
<!-- registry:rows:start -->
<!-- registry:rows:end -->
</tbody></table>
<script id="registry-data" type="application/json">
[]
</script>
</body></html>
"""


def test_static_rows_stacks_and_stats_render(catalog):
    root = catalog([
        _entry(category="game-dev", description="Tools & <tricks>"),
        _entry(name="Other", repo="TMHSDigital/Other", slug="other",
               type="mcp-server", category="ai", status="experimental",
               npm="@tmhs/other"),
    ])
    (root / "docs" / "index.html").write_text(INDEX_WITH_MARKERS, encoding="utf-8")
    sync.sync_all(root=root, check=False)
    page = (root / "docs" / "index.html").read_text(encoding="utf-8")

    assert page.count('<tr class="row"') == 2 and page.count('<tr class="detail"') == 2
    assert "Tools &amp; &lt;tricks&gt;" in page
    assert 'data-category="game-dev"' in page
    assert 'data-stack="game-dev"' in page and 'data-stack="ai"' in page
    # Categories not in use get no stack link.
    assert 'data-stack="fintech"' not in page
    assert 'class="hide-s st-experimental">experimental<' in page
    assert 'id="stat-repos">2<' in page
    assert "npx" in page and "~/.cursor/plugins/sample-tools" in page
    assert "https://www.npmjs.com/package/@tmhs/other" in page
    assert sync.sync_all(root=root, check=True) is False


def test_crawler_files_managed_when_present(catalog):
    root = catalog([_entry()])
    (root / "docs" / "robots.txt").write_text("", encoding="utf-8")
    assert sync.sync_all(root=root, check=True) is True
    sync.sync_all(root=root, check=False)
    assert "Sitemap:" in (root / "docs" / "robots.txt").read_text(encoding="utf-8")
    assert not (root / "docs" / "sitemap.xml").exists()


def test_counts_singular_and_separators():
    """#331: "1 event", and every count gets a thousands separator."""
    rows = sync.render_tool_rows([
        _entry(skills=1, rules=1200, mcpTools=0, extras={"natives": 12000, "events": 1}),
    ])
    assert '<td class="num">1</td>' in rows
    assert '<td class="num hide-s">1,200</td>' in rows
    assert '<td class="num zero"><span class="sr-only">0</span></td>' in rows
    assert "Also ships 12,000 natives, 1 event." in rows
    assert sync.count_label(1, "MCP tool", "MCP tools") == "1 MCP tool"


def test_missing_category_is_the_default():
    """#340: an entry without category filters as developer-tooling."""
    entry = _entry()
    entry.pop("category", None)
    assert 'data-category="developer-tooling"' in sync.render_tool_rows([entry])
    assert 'data-stack="developer-tooling"' in sync.render_stacks([entry])


def test_markdown_tables_skip_archived_and_escape_pipes():
    """#341: the tables follow the same rule as the totals, and a | in a
    name cannot break a row."""
    entries = [
        _entry(name="A|B"),
        _entry(name="Gone", slug="gone", repo="TMHSDigital/Gone", status="archived"),
    ]
    for render in (sync.render_readme_tools_table, sync.render_readme_descriptions,
                   sync.render_claude_tools_table):
        table = render(entries)
        assert "A\\|B" in table and "Gone" not in table
        assert len(table.strip().splitlines()) == 3


def test_stacks_are_categories_and_kind_is_a_column():
    """#319: the type is not a stack; it is the sortable Kind column."""
    out = sync.render_stacks([_entry(category="ai")])
    assert 'href="?stack=ai"' in out and 'data-stack="mcp-server"' not in out
    assert out.splitlines()[0].strip() == '<a href="./" data-stack="" aria-current="true">All</a>'
    rows = sync.render_tool_rows([_entry(type="mcp-server")])
    assert 'data-kind="MCP server"' in rows


def test_deprecated_row_is_muted_and_names_the_replacement():
    """#361: a deprecated row is muted and says what to use instead."""
    old = _entry(status="deprecated",
                 deprecation={"sunset": "2027-06-30", "replacement": "new-tools"})
    new = _entry(name="New <Tools>", slug="new-tools", repo="TMHSDigital/New-Tools",
                 homepage="https://tmhsdigital.github.io/New-Tools/")
    rows = sync.render_tool_rows([old, new])
    assert rows.count('<tr class="row deprecated"') == 1
    assert ('Use <a href="https://tmhsdigital.github.io/New-Tools/" target="_blank" '
            'rel="noopener">New &lt;Tools&gt;</a> instead.') in rows
    assert "Sunset 2027-06-30." in rows
    assert 'class="deprecation"' not in sync.render_tool_rows([new])
