#!/usr/bin/env python3
"""Sync derived artifacts from registry.json.

Source of truth: registry.json at the repo root.

Regenerated artifacts:
  - README.md tools table         (between registry:tools:start / :end markers)
  - README.md tool descriptions   (between registry:descriptions:start / :end markers)
  - README.md aggregate stats     (between registry:stats:start / :end markers)
  - docs/index.html embedded JSON (inside <script id="registry-data">)
  - docs/index.html search index  (inside <script id="search-index">)
  - docs/index.html footer version (element id="footerVersion", from VERSION)
  - docs/index.html standards grid (<div class="standards-grid">, from standards/*.md)
  - docs/index.html standards count (element id="standardsCount")
  - docs/index.html pre-rendered filter chips, tool cards and hero stats
                                   (registry:filters / registry:cards markers)
  - docs/search-index.json         (registry-driven; skill/rule/MCP names are
                                    preserved and refreshed out-of-band by
                                    site-template/aggregate_search.py)
  - docs/sitemap.xml and docs/robots.txt
  - registry.schema.json           (JSON Schema from validate_registry.py)
  - CLAUDE.md cataloged tools     (between registry:tools:start / :end markers)
  - CLAUDE.md totals              (between registry:stats:start / :end markers)

Usage:
  python scripts/sync_from_registry.py           # rewrite artifacts in place
  python scripts/sync_from_registry.py --check   # exit 1 if anything would change
  python scripts/sync_from_registry.py --about   # print the gh repo edit command only

No third-party dependencies.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

try:  # imported as scripts.sync_from_registry (tests, scaffold)
    from scripts.validate_registry import (
        CATEGORIES, COUNTED_STATUSES, DEFAULT_CATEGORY, STATUSES, json_schema,
    )
except ImportError:  # run directly as scripts/sync_from_registry.py
    from validate_registry import (
        CATEGORIES, COUNTED_STATUSES, DEFAULT_CATEGORY, STATUSES, json_schema,
    )

REPO_ROOT = Path(__file__).resolve().parent.parent
# The fleet-site anchor helper lives in site-template/ (it must import from
# a sparse checkout of that folder alone), so it is shared from there (#323).
_SITE_TEMPLATE = str(REPO_ROOT / "site-template")
if _SITE_TEMPLATE not in sys.path:
    sys.path.insert(0, _SITE_TEMPLATE)
from site_anchors import RULE, SKILL, TOOL, anchor_ids  # noqa: E402
REGISTRY_PATH = REPO_ROOT / "registry.json"
README_PATH = REPO_ROOT / "README.md"
CLAUDE_PATH = REPO_ROOT / "CLAUDE.md"
INDEX_PATH = REPO_ROOT / "docs" / "index.html"
SEARCH_INDEX_PATH = REPO_ROOT / "docs" / "search-index.json"
VERSION_PATH = REPO_ROOT / "VERSION"
STANDARDS_DIR = REPO_ROOT / "standards"

TYPE_DISPLAY = {
    "cursor-plugin": "Plugin",
    "mcp-server": "MCP Server",
}

STANDARDS_REPO_BLOB = (
    "https://github.com/TMHSDigital/Developer-Tools-Directory/blob/main/standards"
)

# The standards grid follows the Quick Reference table in standards/README.md
# (the authoritative index): its order, titles and summaries (#192). A
# standards/*.md file missing from that table still gets a card, after the
# listed ones, titled from its H1.
_QUICK_REF_ROW = re.compile(r"^\|\s*\[([^\]]+)\]\(([\w.-]+)\.md\)\s*\|\s*(.*?)\s*\|\s*$")


def standards_index(standards_dir: "Path | None" = None) -> list[tuple[str, str, str]]:
    """(slug, title, summary) rows from standards/README.md, in order."""
    readme = (standards_dir or STANDARDS_DIR) / "README.md"
    if not readme.is_file():
        return []
    rows = []
    for line in readme.read_text(encoding="utf-8").splitlines():
        m = _QUICK_REF_ROW.match(line.strip())
        if m:
            title, slug, summary = m.groups()
            rows.append((slug, title.strip(), summary.replace("`", "").strip()))
    return rows


# Search-index entry fields that come from the registry. Skill/rule/MCP-tool
# name arrays are preserved from the existing index (refreshed out-of-band by
# site-template/aggregate_search.py against local repo checkouts).
SEARCH_ARRAY_FIELDS = ("skills", "rules", "mcpTools")
# Anchor kind for each name array: a fleet site gives the row for a skill,
# rule or MCP tool the id ``<kind>-<slug>`` (site-template/site_anchors.py).
SEARCH_ANCHOR_KINDS = {"skills": SKILL, "rules": RULE, "mcpTools": TOOL}
# pagesType of a homepage built from site-template/, whose rows carry those
# ids. mkdocs sites and npm pages do not.
FLEET_SITE_PAGES_TYPES = ("static",)


def load_registry(registry_path: Path = REGISTRY_PATH) -> list[dict[str, Any]]:
    with registry_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise SystemExit("registry.json must be a JSON array")
    return data


def fmt_cell(value: Any) -> str:
    if value is None or value == "":
        return "-"
    return str(value)


def md_cell(value: Any) -> str:
    """A Markdown table cell: a ``|`` in the value would end the cell (#341)."""
    return str(value).replace("|", "\\|")


def shown_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The entries the catalog shows and counts: COUNTED_STATUSES, every
    status except archived. Tables, cards and totals all use this rule."""
    return [e for e in entries if e.get("status", "active") in COUNTED_STATUSES]


def category_of(entry: dict[str, Any]) -> str:
    """The entry's catalog category; an entry without one is in
    DEFAULT_CATEGORY, as the schema documents (#340)."""
    return entry.get("category") or DEFAULT_CATEGORY


def render_readme_tools_table(entries: list[dict[str, Any]]) -> str:
    lines = [
        "| Tool | Type | Skills | Rules | MCP&nbsp;Tools | Links |",
        "|:-----|:-----|-------:|------:|------:|:------|",
    ]
    for e in shown_entries(entries):
        type_display = TYPE_DISPLAY.get(e["type"], e["type"])
        repo_url = f"https://github.com/{e['repo']}"
        homepage = e.get("homepage") or ""
        npm = e.get("npm") or ""
        skills = fmt_cell(e.get("skills")) if e["type"] != "mcp-server" else "-"
        rules = fmt_cell(e.get("rules")) if e["type"] != "mcp-server" else "-"
        mcp = fmt_cell(e.get("mcpTools"))
        links = [
            f"[![Repo](https://img.shields.io/badge/repo-blue?logo=github)]({repo_url})"
        ]
        pages_type = e.get("pagesType", "static")
        if homepage and pages_type != "none":
            links.append(
                f"[![Docs](https://img.shields.io/badge/docs-7c3aed)]({homepage})"
            )
        if npm:
            links.append(
                f"[![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/{npm})"
            )
        lines.append(
            f"| **{md_cell(e['name'])}** | {type_display} | {skills} | {rules} | {mcp} | {' '.join(links)} |"
        )
    return "\n".join(lines) + "\n"


def render_readme_descriptions(entries: list[dict[str, Any]]) -> str:
    lines = [
        "| Tool | Description |",
        "|:-----|:------------|",
    ]
    for e in shown_entries(entries):
        lines.append(f"| **{md_cell(e['name'])}** | {md_cell(e['description'])} |")
    return "\n".join(lines) + "\n"


def aggregate_stats(entries: list[dict[str, Any]]) -> dict[str, int]:
    # One rule for every aggregate: COUNTED_STATUSES (every status except
    # archived) from scripts/validate_registry.py.
    visible = shown_entries(entries)
    return {
        "repos": len(visible),
        "skills": sum(int(e.get("skills") or 0) for e in visible),
        "rules": sum(int(e.get("rules") or 0) for e in visible),
        "mcpTools": sum(int(e.get("mcpTools") or 0) for e in visible),
    }


def render_readme_stats(entries: list[dict[str, Any]]) -> str:
    s = aggregate_stats(entries)
    return (
        "<p align=\"center\">\n"
        f" {s['repos']} repos &nbsp;&bull;&nbsp; {s['skills']} skills "
        f"&nbsp;&bull;&nbsp; {s['rules']} rules "
        f"&nbsp;&bull;&nbsp; {s['mcpTools']} MCP tools\n"
        "</p>\n"
    )


def render_claude_tools_table(entries: list[dict[str, Any]]) -> str:
    lines = [
        "| Tool | Type | Skills | Rules | MCP Tools |",
        "|------|------|-------:|------:|----------:|",
    ]
    for e in shown_entries(entries):
        type_display = TYPE_DISPLAY.get(e["type"], e["type"])
        skills = e.get("skills") if e["type"] != "mcp-server" else 0
        rules = e.get("rules") if e["type"] != "mcp-server" else 0
        lines.append(
            f"| {md_cell(e['name'])} | {type_display} | {skills or 0} | {rules or 0} | {e.get('mcpTools', 0)} |"
        )
    return "\n".join(lines) + "\n"


def render_claude_stats(entries: list[dict[str, Any]]) -> str:
    s = aggregate_stats(entries)
    return (
        f"**Totals:** {s['skills']} skills, {s['rules']} rules, "
        f"{s['mcpTools']} MCP tools across {s['repos']} repos\n"
    )


def script_safe_json(data: Any) -> str:
    """Serialize *data* for embedding inside a ``<script>`` element.

    ``<``, ``>`` and ``&`` are emitted as JSON unicode escapes so a registry
    string can never close the script block or open an HTML comment. The
    output is still valid JSON and parses back to the same value."""
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render_embedded_registry(entries: list[dict[str, Any]]) -> str:
    return script_safe_json(entries)


# Status filter order: the default status first, then lifecycle order.
STATUS_ORDER = ("active",) + tuple(s for s in STATUSES if s != "active")
# Type filter options, in display order.
TYPE_FILTERS = (("cursor-plugin", "Plugins"), ("mcp-server", "MCP Servers"))


def render_filters(entries: list[dict[str, Any]]) -> str:
    """Filters: a type select, one chip per category in use (in CATEGORIES
    order), then a status select. Type and category are separate controls so
    they combine (#319). Generated so a new category or tool can never be
    left without a filter (DTD#115)."""
    esc = html.escape
    used = {category_of(e) for e in shown_entries(entries)}
    chips = [("all", "All")] + [
        (slug, label) for slug, label in CATEGORIES.items() if slug in used
    ]
    lines = ['    <label class="sr-only" for="typeFilter">Filter by type</label>']
    lines.append('    <select id="typeFilter" class="status-filter">')
    lines.append('      <option value="all">Any type</option>')
    for value, label in TYPE_FILTERS:
        lines.append(f'      <option value="{esc(value)}">{esc(label)}</option>')
    lines.append("    </select>")
    for value, label in chips:
        active = value == "all"
        lines.append(
            f'    <button type="button" class="filter-btn{" active" if active else ""}" '
            f'data-filter="{esc(value)}" aria-pressed="{"true" if active else "false"}">'
            f"{esc(label)}</button>"
        )
    statuses = [
        s for s in STATUS_ORDER
        if s in COUNTED_STATUSES and any(e.get("status") == s for e in entries)
    ]
    lines.append('    <label class="sr-only" for="statusFilter">Filter by status</label>')
    lines.append('    <select id="statusFilter" class="status-filter">')
    lines.append('      <option value="all">Any status</option>')
    for s in statuses:
        lines.append(f'      <option value="{esc(s)}">{esc(s.capitalize())}</option>')
    lines.append("    </select>")
    return "\n".join(lines) + "\n"


# Link icons for the card footers (static markup; the page script never
# builds cards, #169).
_REPO_SVG = (
    '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 '
    '3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23'
    '-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87'
    '.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64'
    '-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 '
    '2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 '
    '8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>'
)
_DOCS_SVG = (
    '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4.72 3.22a.75.75 0 '
    '011.06 0l3.75 3.75a.75.75 0 010 1.06l-3.75 3.75a.75.75 0 01-1.06-1.06L7.94 8 4.72 4.78a.75.75 0 '
    '010-1.06z"/><path d="M10.72 3.22a.75.75 0 011.06 0l3.75 3.75a.75.75 0 010 1.06l-3.75 3.75a.75.75 0 '
    '11-1.06-1.06L13.94 8l-3.22-3.22a.75.75 0 010-1.06z"/></svg>'
)
_NPM_SVG = (
    '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M0 0v16h16V0H0zm13 '
    '13H8V5h2.5v5.5H13V3H3v10h10V0z"/></svg>'
)


def _card_link(href: str, icon: str, label: str) -> str:
    return (
        f'<a class="card-link" href="{href}" target="_blank" rel="noopener">'
        f'<span aria-hidden="true">{icon}</span>{label}</a>'
    )


def card_stat(n: int, one: str, many: str) -> str:
    """One card stat: singular label for 1, and a thousands separator on
    every count (#331). The hero numbers stay unformatted: the page script
    parses them to animate."""
    label = one if n == 1 else many
    return f'<span class="card-stat"><strong>{n:,}</strong> {html.escape(label)}</span>'


def render_deprecation_notice(entry: dict[str, Any], by_slug: dict[Any, dict[str, Any]]) -> str:
    """The "Use X instead" line on a deprecated card (#361), from the
    entry's optional deprecation object (sunset date, replacement slug)."""
    dep = entry.get("deprecation")
    if entry.get("status") != "deprecated" or not isinstance(dep, dict):
        return ""
    esc = html.escape
    bits = []
    replacement = by_slug.get(dep.get("replacement"))
    if replacement:
        href = replacement.get("homepage") or f'https://github.com/{replacement["repo"]}'
        bits.append(
            f'Use <a href="{esc(href)}" target="_blank" rel="noopener">'
            f'{esc(replacement["name"])}</a> instead.'
        )
    if dep.get("sunset"):
        bits.append(f'Sunset {esc(str(dep["sunset"]))}.')
    if not bits:
        return ""
    return f'        <p class="card-deprecation">Deprecated. {" ".join(bits)}</p>'


def render_static_cards(entries: list[dict[str, Any]]) -> str:
    """The catalog's tool cards. This is the only card renderer: the page
    script filters these cards in place and never rebuilds them (#169), so
    crawlers, visitors without JavaScript and everyone else see the same
    markup."""
    esc = html.escape
    by_slug = {e.get("slug"): e for e in entries}
    out = []
    for e in shown_entries(entries):  # archived tools are not shown
        status = e.get("status", "active")
        is_mcp = e["type"] == "mcp-server"
        attrs = (
            f'data-type="{esc(e["type"])}" data-category="{esc(category_of(e))}" '
            f'data-status="{esc(status)}" data-slug="{esc(e["slug"])}"'
        )
        # lifecycle.md: a deprecated card is muted.
        card_class = "tool-card card-deprecated" if status == "deprecated" else "tool-card"
        parts = [f'      <div class="{card_class}" {attrs}>']
        badges = [
            f'<span class="card-badge {"badge-mcp" if is_mcp else "badge-plugin"}">'
            f'{"MCP Server" if is_mcp else "Plugin"}</span>'
        ]
        if status != "active":
            badges.append(
                f'<span class="card-badge badge-status badge-status-{esc(status)}">{esc(status)}</span>'
            )
        parts.append(
            f'        <div class="card-header"><span class="card-title">{esc(e["name"])}</span>'
            f'<div class="card-badges">{"".join(badges)}</div></div>'
        )
        parts.append(f'        <p class="card-description">{esc(e.get("description", ""))}</p>')
        notice = render_deprecation_notice(e, by_slug)
        if notice:
            parts.append(notice)
        stats = []
        for field, one, many in (
            ("skills", "skill", "skills"), ("rules", "rule", "rules"),
            ("mcpTools", "MCP tool", "MCP tools"),
        ):
            if int(e.get(field) or 0) > 0:
                stats.append(card_stat(int(e[field]), one, many))
        for key, value in (e.get("extras") or {}).items():
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                one = key[:-1] if key.endswith("s") and len(key) > 1 else key
                stats.append(card_stat(value, one, key))
        parts.append(f'        <div class="card-stats">{"".join(stats)}</div>')
        topics = "".join(
            f'<span class="topic-tag">{esc(t)}</span>' for t in (e.get("topics") or [])[:5]
        )
        parts.append(f'        <div class="card-topics">{topics}</div>')
        links = [_card_link(f'https://github.com/{esc(e["repo"])}', _REPO_SVG, "Repository")]
        # Same rule as the README table: no Docs link for a tool that
        # publishes no site.
        if e.get("homepage") and e.get("pagesType") != "none":
            links.append(_card_link(esc(e["homepage"]), _DOCS_SVG, "Docs"))
        if e.get("npm"):
            links.append(
                _card_link(f'https://www.npmjs.com/package/{esc(e["npm"])}', _NPM_SVG, "npm")
            )
        parts.append(f'        <div class="card-links">{"".join(links)}</div>')
        parts.append("      </div>")
        out.append("\n".join(parts))
    return "\n".join(out) + "\n"


SITEMAP_URL = "https://tmhsdigital.github.io/Developer-Tools-Directory/"


def render_sitemap() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{SITEMAP_URL}</loc></url>\n"
        "</urlset>\n"
    )


def render_robots() -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {SITEMAP_URL}sitemap.xml\n"


def list_standards(standards_dir: Path = STANDARDS_DIR) -> list[str]:
    """Return standard slugs present on disk (``*.md`` minus ``README``)."""
    return sorted(
        p.stem for p in standards_dir.glob("*.md") if p.stem.lower() != "readme"
    )


def ordered_standards(present: list[str], standards_dir: Path = STANDARDS_DIR) -> list[str]:
    """standards/README.md order first, then any unlisted files alphabetically."""
    listed = [slug for slug, _t, _s in standards_index(standards_dir)]
    known = [s for s in listed if s in present]
    extra = sorted(s for s in present if s not in listed)
    return known + extra


def standard_title_desc(slug: str, standards_dir: Path = STANDARDS_DIR) -> tuple[str, str]:
    """Plain-text title and description (callers escape them)."""
    for row_slug, title, summary in standards_index(standards_dir):
        if row_slug == slug:
            return title, summary
    # Fallback for a standard missing from the README: H1 + first paragraph.
    title = slug.replace("-", " ").title()
    desc = ""
    md = standards_dir / f"{slug}.md"
    if md.is_file():
        lines = md.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if line.startswith("# "):
                title = line[2:].strip()
                for nxt in lines[i + 1:]:
                    s = nxt.strip()
                    if s and not s.startswith("#"):
                        desc = s[:120]
                        break
                break
    return title, desc


def render_standards_grid(present: list[str], standards_dir: Path = STANDARDS_DIR) -> str:
    # Titles and descriptions of unmapped standards come from Markdown, so
    # they are escaped like every other generated value (#186). Escaping also
    # keeps the grid free of "</div>", which replace_standards_grid relies on.
    esc = html.escape
    cards = []
    for slug in ordered_standards(present, standards_dir):
        title, desc = standard_title_desc(slug, standards_dir)
        cards.append(
            f'          <a href="{STANDARDS_REPO_BLOB}/{esc(slug)}.md" '
            f'class="standard-card" target="_blank" rel="noopener">'
            f"<h3>{esc(title)}</h3><p>{esc(desc)}</p></a>"
        )
    body = "\n" + "\n".join(cards) + "\n        "
    assert "</div>" not in body
    return body


def read_version(version_path: Path = VERSION_PATH) -> str:
    return "v" + version_path.read_text(encoding="utf-8").strip()


def build_search_index(
    entries: list[dict[str, Any]], existing: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Registry-driven search index. Basic fields come from the registry;
    skill/rule/MCP-tool name arrays are preserved from *existing* so the
    out-of-band aggregate_search refresh is not clobbered by a sync."""
    index = []
    for e in entries:
        slug = e.get("slug", "")
        prior = existing.get(slug, {})
        entry = {
            "name": e["name"],
            "slug": slug,
            "description": e.get("description", ""),
            "type": e.get("type", ""),
            "topics": e.get("topics", []),
            "npm": e.get("npm", "") or "",
            "url": f"https://github.com/{e['repo']}",
            "homepage": e.get("homepage", ""),
        }
        for field in SEARCH_ARRAY_FIELDS:
            entry[field] = list(prior.get(field, []))
        if e.get("pagesType") in FLEET_SITE_PAGES_TYPES and entry["homepage"]:
            set_site_anchors(entry)
        index.append(entry)
    return index


def set_site_anchors(entry: dict[str, Any]) -> None:
    """Store, beside each name array, the row ids the tool's fleet site gives
    those names, so a catalog search hit can link to
    ``<homepage>#<id>`` (#323). Call again whenever the names change."""
    entry["anchors"] = {
        field: anchor_ids(kind, [str(n) for n in entry.get(field, [])])
        for field, kind in SEARCH_ANCHOR_KINDS.items()
    }


def render_search_index(index: list[dict[str, Any]]) -> str:
    return script_safe_json(index)


def load_existing_search_index(
    path: Path = SEARCH_INDEX_PATH,
) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("expected a JSON array")
    except (ValueError, OSError) as exc:
        raise SystemExit(
            f"Cannot parse existing search index {path}: {exc}. "
            "Refusing to overwrite it."
        ) from exc
    return {e["slug"]: e for e in data if isinstance(e, dict) and e.get("slug")}


def replace_between(
    text: str, start_marker: str, end_marker: str, new_body: str, path: Path
) -> str:
    pattern = re.compile(
        re.escape(start_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL,
    )
    if not pattern.search(text):
        raise SystemExit(
            f"Markers not found in {path}: '{start_marker}' / '{end_marker}'"
        )
    replacement = f"{start_marker}\n{new_body.rstrip()}\n{end_marker}"
    # A callable replacement keeps backslashes in generated content literal.
    return pattern.sub(lambda _m: replacement, text, count=1)


def replace_script_block(text: str, new_body: str, block_id: str = "registry-data") -> str:
    pattern = re.compile(
        r'(<script id="' + re.escape(block_id) + r'" type="application/json">)(.*?)(</script>)',
        re.DOTALL,
    )
    if not pattern.search(text):
        raise SystemExit(
            f'Could not find <script id="{block_id}" ...> in docs/index.html'
        )
    return pattern.sub(
        lambda m: m.group(1) + "\n" + new_body + "\n" + m.group(3), text, count=1
    )


def replace_element_text_by_id(text: str, elem_id: str, new_text: str, path: Path) -> str:
    """Replace the inner text of the first element carrying ``id="elem_id"``."""
    pattern = re.compile(
        r'(<[a-zA-Z][\w-]*\b[^>]*\bid="' + re.escape(elem_id) + r'"[^>]*>)(.*?)(</[a-zA-Z][\w-]*>)',
        re.DOTALL,
    )
    if not pattern.search(text):
        raise SystemExit(f'Element id="{elem_id}" not found in {path}')
    return pattern.sub(lambda m: m.group(1) + new_text + m.group(3), text, count=1)


def replace_standards_grid(text: str, new_body: str, path: Path) -> str:
    pattern = re.compile(
        r'(<div class="standards-grid">)(.*?)(</div>)',
        re.DOTALL,
    )
    if not pattern.search(text):
        raise SystemExit(f'<div class="standards-grid"> not found in {path}')
    return pattern.sub(lambda m: m.group(1) + new_body + m.group(3), text, count=1)


def sync_readme(entries: list[dict[str, Any]], check: bool, root: Path = REPO_ROOT) -> bool:
    readme_path = root / "README.md"
    current = readme_path.read_text(encoding="utf-8")
    new = current
    new = replace_between(
        new,
        "<!-- registry:tools:start -->",
        "<!-- registry:tools:end -->",
        render_readme_tools_table(entries),
        readme_path,
    )
    new = replace_between(
        new,
        "<!-- registry:descriptions:start -->",
        "<!-- registry:descriptions:end -->",
        render_readme_descriptions(entries),
        readme_path,
    )
    new = replace_between(
        new,
        "<!-- registry:stats:start -->",
        "<!-- registry:stats:end -->",
        render_readme_stats(entries),
        readme_path,
    )
    return write_if_changed(readme_path, current, new, check, root)


def sync_claude(entries: list[dict[str, Any]], check: bool, root: Path = REPO_ROOT) -> bool:
    claude_path = root / "CLAUDE.md"
    current = claude_path.read_text(encoding="utf-8")
    new = current
    new = replace_between(
        new,
        "<!-- registry:tools:start -->",
        "<!-- registry:tools:end -->",
        render_claude_tools_table(entries),
        claude_path,
    )
    new = replace_between(
        new,
        "<!-- registry:stats:start -->",
        "<!-- registry:stats:end -->",
        render_claude_stats(entries),
        claude_path,
    )
    return write_if_changed(claude_path, current, new, check, root)


def sync_index(entries: list[dict[str, Any]], check: bool, root: Path = REPO_ROOT) -> bool:
    """Reconcile every registry-derived region of docs/index.html, plus the
    docs/search-index.json companion file.

    The embedded registry block is always required. The search index, footer
    version, and standards grid/count are best-effort: each is rewritten only
    when its anchor (and, for the version/standards, its source) is present, so
    a minimal catalog without a VERSION file or standards/ directory is left
    untouched rather than crashing or being blanked."""
    index_path = root / "docs" / "index.html"
    search_path = root / "docs" / "search-index.json"
    current = index_path.read_text(encoding="utf-8")
    new = replace_script_block(current, render_embedded_registry(entries))

    # Search index: reconcile the companion file and mirror it into the inline
    # fallback block. Skip entirely when the catalog has no inline block.
    search_drift = False
    if '<script id="search-index"' in new:
        existing = load_existing_search_index(search_path)
        search_index = build_search_index(entries, existing)
        new = replace_script_block(new, render_search_index(search_index), "search-index")
        file_current = search_path.read_text(encoding="utf-8") if search_path.is_file() else ""
        file_new = render_search_index(search_index) + "\n"
        search_drift = write_if_changed(search_path, file_current, file_new, check, root)

    # Footer version, sourced from the VERSION file.
    version_path = root / "VERSION"
    if version_path.is_file() and 'id="footerVersion"' in new:
        new = replace_element_text_by_id(
            new, "footerVersion", read_version(version_path), index_path
        )

    # Standards grid and count, sourced from the standards/*.md listing.
    present = list_standards(root / "standards")
    if present and 'class="standards-grid"' in new:
        new = replace_standards_grid(
            new, render_standards_grid(present, root / "standards"), index_path
        )
        if 'id="standardsCount"' in new:
            new = replace_element_text_by_id(
                new, "standardsCount", str(len(present)), index_path
            )

    # Server-rendered filters, cards, and hero stats (no-JS / crawler view).
    if "<!-- registry:filters:start -->" in new:
        new = replace_between(
            new, "<!-- registry:filters:start -->", "<!-- registry:filters:end -->",
            render_filters(entries), index_path,
        )
    if "<!-- registry:cards:start -->" in new:
        new = replace_between(
            new, "<!-- registry:cards:start -->", "<!-- registry:cards:end -->",
            render_static_cards(entries), index_path,
        )
    stats = aggregate_stats(entries)
    for elem_id, key in (
        ("stat-repos", "repos"), ("stat-skills", "skills"),
        ("stat-rules", "rules"), ("stat-mcp", "mcpTools"),
    ):
        if f'id="{elem_id}"' in new:
            new = replace_element_text_by_id(new, elem_id, str(stats[key]), index_path)

    html_drift = write_if_changed(index_path, current, new, check, root)

    # Crawler files live next to the page; only managed when already present
    # so a minimal catalog is not forced to carry them.
    seo_drift = False
    for name, body in (("sitemap.xml", render_sitemap()), ("robots.txt", render_robots())):
        path = root / "docs" / name
        if path.is_file():
            seo_drift |= write_if_changed(
                path, path.read_text(encoding="utf-8"), body, check, root
            )
    return html_drift or search_drift or seo_drift


DIFF_MAX_LINES = 40
DIFF_MAX_WIDTH = 160


def _clip(line: str, at: int) -> str:
    """A long line (the embedded JSON is one line) cut to a window around
    column ``at``, where it first differs from the other side."""
    if len(line) <= DIFF_MAX_WIDTH:
        return line
    start = max(0, min(at - DIFF_MAX_WIDTH // 2, len(line) - DIFF_MAX_WIDTH))
    head = "..." if start > 0 else ""
    tail = "..." if start + DIFF_MAX_WIDTH < len(line) else ""
    return head + line[start:start + DIFF_MAX_WIDTH] + tail


def drift_excerpt(current: str, new: str, name: str) -> str:
    """A short unified diff of what the sync would change (#194): at most
    DIFF_MAX_LINES lines, each clipped to the region that differs."""
    import difflib

    old_lines, new_lines = current.splitlines(), new.splitlines()
    out: list[str] = []
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        out.append(f"@@ {name} line {i1 + 1} @@")
        olds, news = old_lines[i1:i2], new_lines[j1:j2]
        for k in range(max(len(olds), len(news))):
            o = olds[k] if k < len(olds) else None
            n = news[k] if k < len(news) else None
            at = 0
            if o is not None and n is not None:
                at = next((x for x, (a, b) in enumerate(zip(o, n)) if a != b), min(len(o), len(n)))
            if o is not None:
                out.append("-" + _clip(o, at))
            if n is not None:
                out.append("+" + _clip(n, at))
        if len(out) >= DIFF_MAX_LINES:
            break
    if len(out) > DIFF_MAX_LINES:
        out = out[:DIFF_MAX_LINES] + ["... (diff truncated)"]
    return "\n".join("    " + line for line in out)


def write_if_changed(
    path: Path, current: str, new: str, check: bool, root: Path = REPO_ROOT
) -> bool:
    if current == new:
        return False
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = path
    if check:
        print(f"DRIFT: {rel} is out of sync with registry.json", file=sys.stderr)
        print(drift_excerpt(current, new, str(rel)), file=sys.stderr)
        print("Fix: run python scripts/sync_from_registry.py and commit the result.", file=sys.stderr)
        return True
    path.write_text(new, encoding="utf-8", newline="\n")
    print(f"updated: {rel}")
    return True


def render_registry_schema() -> str:
    return json.dumps(json_schema(), indent=2, ensure_ascii=False) + "\n"


def sync_schema(check: bool, root: Path = REPO_ROOT) -> bool:
    """registry.schema.json, generated from the validator's constants
    (#182). Managed only when the file exists, like the crawler files, so a
    minimal catalog copy is not forced to carry it."""
    path = root / "registry.schema.json"
    if not path.is_file():
        return False
    return write_if_changed(path, path.read_text(encoding="utf-8"), render_registry_schema(), check, root)


def sync_all(root: Path = REPO_ROOT, check: bool = False) -> bool:
    """Regenerate (or check) every derived artifact under ``root`` from
    ``root/registry.json``. Returns True if anything drifted (check mode)
    or changed (write mode). Used by both the CLI and the scaffold's
    auto-registration so there is a single sync code path."""
    entries = load_registry(root / "registry.json")
    drift = False
    drift |= sync_readme(entries, check, root)
    drift |= sync_claude(entries, check, root)
    drift |= sync_index(entries, check, root)
    drift |= sync_schema(check, root)
    return drift


def about_command(entries: list[dict[str, Any]]) -> str:
    s = aggregate_stats(entries)
    description = (
        f"Centralized catalog, standards, and scaffolding for {s['repos']} TMHSDigital "
        f"developer tools - {s['skills']} skills, {s['rules']} rules, "
        f"{s['mcpTools']} MCP tools"
    )
    topics = sorted(
        {"cursor-plugin", "mcp-server", "developer-tools", "scaffold", "standards"}
    )
    topic_args = " ".join(f'--add-topic {t}' for t in topics)
    return (
        "gh repo edit TMHSDigital/Developer-Tools-Directory "
        f'--description "{description}" '
        '--homepage "https://tmhsdigital.github.io/Developer-Tools-Directory/" '
        f"{topic_args}"
    )


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if any artifact is out of sync; do not write files.",
    )
    parser.add_argument(
        "--about",
        action="store_true",
        help="Print the gh repo edit command to update the GitHub About section and exit.",
    )
    args = parser.parse_args(argv)

    entries = load_registry()

    if args.about:
        print(about_command(entries))
        return 0

    drift = sync_all(REPO_ROOT, args.check)

    if args.check:
        if drift:
            print(
                "Run: python scripts/sync_from_registry.py",
                file=sys.stderr,
            )
            return 1
        print("registry sync: ok")
        return 0

    if not drift:
        print("registry sync: no changes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
