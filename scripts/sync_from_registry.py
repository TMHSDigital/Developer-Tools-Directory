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
  - docs/index.html standards list (registry:standards markers, from standards/*.md)
  - docs/index.html standards count (element id="standardsCount")
  - docs/index.html design tokens (editorial-tokens markers, copied from
                                   site-template/editorial-tokens.css)
  - docs/index.html pre-rendered stack links, tools table rows (with the
                                   derived install text) and intro counts
                                   (registry:stacks / registry:rows markers)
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

# The standards list follows the Quick Reference table in standards/README.md
# (the authoritative index): its order, titles and summaries (#192). A
# standards/*.md file missing from that table still gets an item, after the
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
    status except archived. Tables, rows and totals all use this rule."""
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


# Status sort order in the tools table: the most usable statuses first, then
# lifecycle order.
_USABLE_FIRST = ("active", "beta", "experimental")
STATUS_ORDER = _USABLE_FIRST + tuple(s for s in STATUSES if s not in _USABLE_FIRST)
# Kind column labels.
KIND_LABEL = {"cursor-plugin": "Plugin", "mcp-server": "MCP server"}
# Names listed per kind in a row's detail before "+N more".
DETAIL_LIST_LIMIT = 10


def render_stacks(entries: list[dict[str, Any]]) -> str:
    """Stack links: All, then one link per category in use (in CATEGORIES
    order). Generated so a new category or tool can never be left without a
    link (DTD#115). Plain links (?stack=<slug>), so they are real URLs; the
    page script filters in place instead of reloading."""
    esc = html.escape
    used = {category_of(e) for e in shown_entries(entries)}
    lines = ['    <a href="./" data-stack="" aria-current="true">All</a>']
    for slug, label in CATEGORIES.items():
        if slug in used:
            lines.append(f'    <a href="?stack={esc(slug)}" data-stack="{esc(slug)}">{esc(label)}</a>')
    return "\n".join(lines) + "\n"


def mcp_config(npm: str) -> str:
    """The MCP config block for an npm-published server: ``npx -y <npm>``
    under a key named after the package (``@tmhs/docker-mcp`` -> docker-mcp)."""
    key = npm.split("/", 1)[-1]
    return json.dumps({"mcpServers": {key: {"command": "npx", "args": ["-y", npm]}}}, indent=2)


def install_steps(entry: dict[str, Any]) -> list[tuple[str, str]]:
    """(label, text) install steps derived from the registry entry (no
    install field): an npm-published MCP server gets its MCP config; a
    Cursor plugin is cloned into ~/.cursor/plugins/<slug>, plus the MCP
    config when it ships an npm companion; anything else is a clone of the
    repository. The first step is what the row's Copy button copies."""
    repo_url = f"https://github.com/{entry['repo']}.git"
    npm = entry.get("npm") or ""
    steps: list[tuple[str, str]] = []
    if entry.get("type") == "cursor-plugin":
        steps.append(("Clone into the Cursor plugins folder",
                      f"git clone {repo_url} ~/.cursor/plugins/{entry['slug']}"))
        if npm:
            steps.append(("Its MCP server: add to .cursor/mcp.json (Cursor) or .mcp.json (Claude Code)",
                          mcp_config(npm)))
    elif npm:
        steps.append(("Add to .cursor/mcp.json (Cursor) or .mcp.json (Claude Code)", mcp_config(npm)))
    else:
        steps.append(("Clone the repository", f"git clone {repo_url}"))
    return steps


def count_label(n: int, one: str, many: str) -> str:
    """"1 MCP tool", "1,200 rules": singular for 1 and a thousands separator
    on every count (#331)."""
    return f"{n:,} {one if n == 1 else many}"


def render_deprecation_notice(entry: dict[str, Any], by_slug: dict[Any, dict[str, Any]]) -> str:
    """The "Use X instead" line on a deprecated tool (#361), from the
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
    return f'<p class="deprecation">Deprecated. {" ".join(bits)}</p>'


def _ext_link(href: str, label: str) -> str:
    return f'<a href="{html.escape(href)}" target="_blank" rel="noopener">{html.escape(label)}</a>'


def tool_links(entry: dict[str, Any]) -> list[str]:
    """Docs, Repository and npm links. Same rule as the README table: no
    Docs link for a tool that publishes no site."""
    links = []
    if entry.get("homepage") and entry.get("pagesType") != "none":
        links.append(_ext_link(entry["homepage"], "Docs"))
    links.append(_ext_link(f'https://github.com/{entry["repo"]}', "Repository"))
    if entry.get("npm"):
        links.append(_ext_link(f'https://www.npmjs.com/package/{entry["npm"]}', "npm"))
    return links


def _name_lists(entry: dict[str, Any], indexed: dict[str, Any]) -> str:
    """The skills, MCP tools and rules a tool ships, each linking to its row
    on the tool's fleet site when that site gives rows ids (#323)."""
    esc = html.escape
    home = indexed.get("homepage") or ""
    anchors = indexed.get("anchors") or {}
    out = []
    for field, title in (("skills", "Skills"), ("mcpTools", "MCP tools"), ("rules", "Rules")):
        names = [str(n) for n in indexed.get(field) or []]
        if not names:
            continue
        ids = anchors.get(field) or []
        items = []
        for i, name in enumerate(names[:DETAIL_LIST_LIMIT]):
            anchor = ids[i] if i < len(ids) else ""
            if anchor and home.startswith("https://"):
                items.append(f'<li><a href="{esc(home)}#{esc(anchor)}" target="_blank" rel="noopener">{esc(name)}</a></li>')
            else:
                items.append(f"<li>{esc(name)}</li>")
        more = ""
        if len(names) > DETAIL_LIST_LIMIT:
            more = f'<p class="mut">+{len(names) - DETAIL_LIST_LIMIT:,} more</p>'
        out.append(f'<div><h3>{title} ({len(names):,})</h3><ul>{"".join(items)}</ul>{more}</div>')
    return "".join(out)


def render_tool_rows(
    entries: list[dict[str, Any]], search_index: "list[dict[str, Any]] | None" = None
) -> str:
    """The catalog's tools table body: per shown tool a row and a detail row
    (install steps with Copy, links, extras, topics, and the skill / MCP tool
    / rule names). This is the only renderer: the page script sorts, filters
    and opens these rows in place and never rebuilds them (#169), so
    crawlers, visitors without JavaScript and everyone else see the same
    markup. Without JavaScript every detail row is shown."""
    esc = html.escape
    by_slug = {e.get("slug"): e for e in entries}
    indexed = {i.get("slug"): i for i in (search_index or [])}
    out = []
    for e in shown_entries(entries):  # archived tools are not shown
        slug = esc(e["slug"])
        status = e.get("status", "active")
        kind = KIND_LABEL.get(e["type"], e["type"])
        counts = {f: int(e.get(f) or 0) for f in ("skills", "rules", "mcpTools")}
        rank = STATUS_ORDER.index(status) if status in STATUS_ORDER else len(STATUS_ORDER)
        attrs = (
            f'data-slug="{slug}" data-name="{esc(e["name"])}" data-kind="{esc(kind)}" '
            f'data-category="{esc(category_of(e))}" data-status="{esc(status)}" data-rank="{rank}" '
            f'data-skills="{counts["skills"]}" data-rules="{counts["rules"]}" data-mcp="{counts["mcpTools"]}"'
        )
        # lifecycle.md: a deprecated tool is muted.
        row_class = "row deprecated" if status == "deprecated" else "row"
        name = esc(e["name"])

        def num(n: int, extra: str = "") -> str:
            cls = f"num{extra}"
            return f'<td class="{cls}">{n:,}</td>' if n else f'<td class="{cls} zero"><span class="sr-only">0</span></td>'

        out.append(
            f'      <tr class="{row_class}" id="tool-{slug}" {attrs}>'
            # The tool name is the row header, so a screen reader names
            # each count cell by its tool and column.
            f'<th scope="row" class="name"><button type="button" class="rowbtn" aria-expanded="false" '
            f'aria-controls="detail-{slug}">{name}</button>'
            f'<span class="desc">{esc(e.get("description", ""))}</span></th>'
            f'<td class="hide-s">{esc(kind)}</td>'
            f'<td class="hide-s st-{esc(status)}">{esc(status)}</td>'
            + num(counts["skills"]) + num(counts["rules"], " hide-s") + num(counts["mcpTools"])
            + f'<td class="hide-s inst"><button type="button" class="btn copy" data-copy-slug="{slug}" '
            f'aria-label="Copy install for {name}">Copy</button></td></tr>'
        )
        left = []
        notice = render_deprecation_notice(e, by_slug)
        if notice:
            left.append(notice)
        for label, text in install_steps(e):
            left.append(
                f'<div class="step"><p class="lbl">{esc(label)}</p><pre class="cmd">{esc(text)}</pre>'
                f'<button type="button" class="btn copy">Copy</button></div>'
            )
        left.append(f'<p class="links">{" ".join(tool_links(e))}</p>')
        extras = [
            count_label(v, k[:-1] if k.endswith("s") and len(k) > 1 else k, k)
            for k, v in (e.get("extras") or {}).items()
            if isinstance(v, int) and not isinstance(v, bool) and v > 0
        ]
        if extras:
            left.append(f'<p class="extras">Also ships {esc(", ".join(extras))}.</p>')
        topics = "".join(f'<span class="tag">{esc(t)}</span>' for t in e.get("topics") or [])
        if topics:
            left.append(f'<p class="tags">{topics}</p>')
        lists = _name_lists(e, indexed.get(e["slug"], {}))
        out.append(
            f'      <tr class="detail" id="detail-{slug}" data-slug="{slug}"><td colspan="7">'
            f'<div class="dgrid"><div class="dmain">{"".join(left)}</div>'
            f'<div class="lists">{lists}</div></div></td></tr>'
        )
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


def render_standards_list(present: list[str], standards_dir: Path = STANDARDS_DIR) -> str:
    """One list item per standard, linking to its file. Titles and
    descriptions of unmapped standards come from Markdown, so they are
    escaped like every other generated value (#186)."""
    esc = html.escape
    items = []
    for slug in ordered_standards(present, standards_dir):
        title, desc = standard_title_desc(slug, standards_dir)
        items.append(
            f'      <li><a href="{STANDARDS_REPO_BLOB}/{esc(slug)}.md" target="_blank" rel="noopener">'
            f'{esc(title)}</a><span>{esc(desc)}</span></li>'
        )
    return "\n".join(items) + "\n"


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
    version, and standards list/count are best-effort: each is rewritten only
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
    search_index: "list[dict[str, Any]] | None" = None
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

    # Standards list and count, sourced from the standards/*.md listing.
    present = list_standards(root / "standards")
    if present and "<!-- registry:standards:start -->" in new:
        new = replace_between(
            new, "<!-- registry:standards:start -->", "<!-- registry:standards:end -->",
            render_standards_list(present, root / "standards"), index_path,
        )
        if 'id="standardsCount"' in new:
            new = replace_element_text_by_id(
                new, "standardsCount", str(len(present)), index_path
            )

    # Editorial design tokens, copied from the one source the fleet
    # template also includes.
    tokens_path = root / "site-template" / "editorial-tokens.css"
    if tokens_path.is_file() and "/* editorial-tokens:start */" in new:
        new = replace_between(
            new, "/* editorial-tokens:start */", "/* editorial-tokens:end */",
            tokens_path.read_text(encoding="utf-8"), index_path,
        )

    # Server-rendered stack links, tools table and intro counts (no-JS and
    # crawler view; the page script only sorts and filters them).
    if "<!-- registry:stacks:start -->" in new:
        new = replace_between(
            new, "<!-- registry:stacks:start -->", "<!-- registry:stacks:end -->",
            render_stacks(entries), index_path,
        )
    if "<!-- registry:rows:start -->" in new:
        if search_index is None:
            search_index = build_search_index(entries, load_existing_search_index(search_path))
        new = replace_between(
            new, "<!-- registry:rows:start -->", "<!-- registry:rows:end -->",
            render_tool_rows(entries, search_index), index_path,
        )
    stats = aggregate_stats(entries)
    for elem_id, key in (
        ("stat-repos", "repos"), ("stat-skills", "skills"),
        ("stat-rules", "rules"), ("stat-mcp", "mcpTools"),
    ):
        if f'id="{elem_id}"' in new:
            new = replace_element_text_by_id(new, elem_id, f"{stats[key]:,}", index_path)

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
