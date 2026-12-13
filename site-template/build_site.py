#!/usr/bin/env python3
"""Build a GitHub Pages site from plugin metadata and a Jinja2 template.

Reads .cursor-plugin/plugin.json, site.json, skills/, rules/, and
mcp-tools.json from a tool repository and renders a single-page site.
"""

import argparse
import datetime
import json
import re
import shutil
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from frontmatter_split import split_frontmatter
from rule_files import is_rule_file
from site_anchors import RULE, SKILL, TOOL, anchor_ids


class InputError(ValueError):
    """A repo input file could not be read or parsed. The message names the
    file. Subclasses ValueError so callers that already tolerate a bad JSON
    file (aggregate_search) keep working."""


def load_json(path: Path) -> dict | list:
    # utf-8-sig: files saved by common Windows editors start with a BOM (#309).
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise InputError(f"{path}: {exc}") from exc


def read_text(path: Path) -> str:
    """Read a Markdown input, dropping a leading UTF-8 BOM (#309)."""
    return path.read_text(encoding="utf-8-sig", errors="replace")


DESCRIPTION_LIMIT = 200


def truncate(text: str, limit: int = DESCRIPTION_LIMIT) -> str:
    """Shorten *text* to at most *limit* characters, cutting at a word
    boundary and ending with ``...`` when anything was dropped (#330)."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 3]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip(" ,;:.-") + "..."


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Extract YAML frontmatter and return (metadata_dict, body_after_frontmatter).

    Splitting follows ``frontmatter_split.split_frontmatter`` (#317): an
    unclosed block is not frontmatter, so the whole text is the body.
    """
    fm = split_frontmatter(text)
    if fm is None:
        return {}, text

    meta: dict[str, str] = {}
    for line in fm.lines:
        if ":" in line and not line.strip().startswith("-"):
            key, _, val = line.partition(":")
            meta[key.strip().lower()] = val.strip()

    return meta, fm.body


def _extract_tools_from_frontmatter(lines: list[str]) -> list[str]:
    """Parse a YAML list of tools from frontmatter lines (handles ``tools:`` key)."""
    tools: list[str] = []
    in_tools = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("tools:"):
            in_tools = True
            continue
        if in_tools:
            if stripped.startswith("- "):
                tools.append(stripped[2:].strip())
            else:
                break
    return tools


def _extract_trigger_section(body: str) -> list[str]:
    """Pull bullet items from the ``## Trigger`` section of a SKILL.md body."""
    triggers: list[str] = []
    in_trigger = False
    for line in body.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+Trigger", stripped, re.IGNORECASE):
            in_trigger = True
            continue
        if in_trigger:
            if stripped.startswith("##"):
                break
            if stripped.startswith("- "):
                triggers.append(stripped[2:].strip())
    return triggers


def parse_skills(repo_root: Path) -> list[dict]:
    skills_dir = repo_root / "skills"
    if not skills_dir.is_dir():
        return []

    results = []
    for skill_dir in sorted(skills_dir.iterdir()):
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.is_file():
            continue

        text = read_text(skill_file)
        meta, body = parse_frontmatter(text)

        dir_name = humanize(skill_dir.name)
        name = display_name(meta.get("name", "")) or dir_name
        description = truncate(_unquote(meta.get("description", "")))

        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                description = truncate(stripped)
                break

        if name == dir_name:
            for line in body.splitlines():
                stripped = line.strip()
                if re.match(r"^#\s+\S", stripped):
                    name = re.sub(r"^#+\s*", "", stripped)
                    break

        fm = split_frontmatter(text)
        tools = _extract_tools_from_frontmatter(fm.lines if fm else [])
        triggers = _extract_trigger_section(body)

        results.append({
            "name": name,
            "description": description,
            "category": skill_dir.name,
            "tools": tools,
            "triggers": triggers,
        })

    return results


def parse_rules(repo_root: Path) -> list[dict]:
    rules_dir = repo_root / "rules"
    if not rules_dir.is_dir():
        return []

    results = []
    for rule_file in sorted(rules_dir.iterdir()):
        if not is_rule_file(rule_file):
            continue

        # Frontmatter keys are read as a dict, so their order does not
        # matter: the scaffold writes description before globs (#158).
        meta, body = parse_frontmatter(read_text(rule_file))

        name = humanize(rule_file.stem)
        description = truncate(_unquote(meta.get("description", "")))
        scope = _clean_scope(meta.get("globs") or meta.get("scope") or "")

        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    description = truncate(stripped)
                    break

        results.append({
            "name": name,
            "description": description,
            "scope": scope,
        })

    return results


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _clean_scope(value: str) -> str:
    """``globs`` as written in frontmatter, shown as a plain comma list.
    ``[]`` (the scaffold placeholder) is no scope."""
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    parts = [_unquote(p) for p in value.split(",")]
    return ", ".join(p for p in parts if p)


def parse_changelog(repo_root: Path, max_entries: int = 2) -> list[dict]:
    """Parse a Keep-a-Changelog formatted CHANGELOG.md.

    Returns up to *max_entries* release entries (skipping ``[Unreleased]``),
    each as ``{ version, date, sections: [{ heading, items }] }``.
    """
    changelog_path = repo_root / "CHANGELOG.md"
    if not changelog_path.is_file():
        return []

    if max_entries <= 0:
        return []

    text = read_text(changelog_path)
    entries: list[dict] = []
    current_entry: dict | None = None
    current_section: dict | None = None

    for line in text.splitlines():
        heading_match = re.match(r"^##\s+\[(.+?)\](?:\s*-\s*(.+))?", line)
        if heading_match:
            version = heading_match.group(1)
            date = (heading_match.group(2) or "").strip()
            if version.lower() == "unreleased":
                continue
            if current_entry is not None:
                if current_section:
                    current_entry["sections"].append(current_section)
                entries.append(current_entry)
                if len(entries) >= max_entries:
                    # Return here: the flush below would append the last
                    # section to this entry a second time (#158).
                    return entries
            current_entry = {"version": version, "date": date, "sections": []}
            current_section = None
            continue

        if current_entry is None:
            continue

        sub_match = re.match(r"^###\s+(.+)", line)
        if sub_match:
            if current_section:
                current_entry["sections"].append(current_section)
            current_section = {"heading": sub_match.group(1).strip(), "entries": []}
            continue

        if current_section is not None and line.strip().startswith("- "):
            current_section["entries"].append(line.strip()[2:].strip())

    if current_entry is not None:
        if current_section:
            current_entry["sections"].append(current_section)
        entries.append(current_entry)

    return entries


def load_mcp_tools(repo_root: Path) -> list[dict]:
    mcp_file = repo_root / "mcp-tools.json"
    if not mcp_file.is_file():
        return []
    data = load_json(mcp_file)
    if isinstance(data, list):
        return data
    return []


# Tokens that should render upper-case when humanizing a package name into a
# display name (e.g. "screencast-mcp" -> "Screencast MCP").
_ACRONYMS = {"mcp", "api", "ai", "ui", "cfx", "cli", "sdk", "id", "os", "npm"}
# Words with a fixed mixed-case spelling.
_SPELLINGS = {"ios": "iOS", "macos": "macOS"}


def _humanize_word(word: str) -> str:
    lower = word.lower()
    if lower in _SPELLINGS:
        return _SPELLINGS[lower]
    if lower in _ACRONYMS:
        return word.upper()
    # Capitalize only the first letter: str.title() would also turn
    # "don't" into "Don'T" (#330).
    return word[:1].upper() + word[1:]


def humanize(slug: str) -> str:
    """Turn a slug (``ios-mcp-setup``) into a display name (``iOS MCP Setup``)."""
    words = [w for w in re.split(r"[-_\s]+", slug) if w]
    return " ".join(_humanize_word(w) for w in words)


def display_name(name: str) -> str:
    """A frontmatter ``name``: kept verbatim when it already reads as a
    display name (has uppercase or spaces), humanized when it is a slug."""
    name = _unquote(name)
    if name != name.lower() or " " in name:
        return name
    return humanize(name)


def _humanize_package_name(name: str) -> str:
    """Turn an npm package name into a display name. ``@tmhs/screencast-mcp``
    becomes ``Screencast MCP``."""
    base = name.split("/")[-1] if name else ""
    return humanize(base)


def _clean_repo_url(url: str) -> str:
    url = re.sub(r"^git\+", "", url or "")
    url = re.sub(r"\.git$", "", url)
    return url


def load_plugin_meta(repo_root: Path, site: dict) -> dict:
    """Return the plugin metadata the template needs.

    Prefer ``.cursor-plugin/plugin.json`` when present (cursor plugins). When it
    is absent (MCP server repos do not ship one) fall back to ``site.json`` plus
    ``package.json`` for the display name, description, repository, version, and
    license, so the shared template can build an MCP-server site without a
    synthesized manifest."""
    plugin_path = repo_root / ".cursor-plugin" / "plugin.json"
    if plugin_path.is_file():
        return load_json(plugin_path)

    pkg_path = repo_root / "package.json"
    pkg = load_json(pkg_path) if pkg_path.is_file() else {}
    if not pkg and not site:
        print(
            f"ERROR: {plugin_path} not found and no package.json/site.json to "
            "fall back to",
            file=sys.stderr,
        )
        sys.exit(1)

    links = site.get("links") or {}
    repo = links.get("github", "")
    if not repo:
        repository = pkg.get("repository")
        if isinstance(repository, dict):
            repo = _clean_repo_url(repository.get("url", ""))
        elif isinstance(repository, str):
            repo = _clean_repo_url(repository)

    display = (
        site.get("title")
        or site.get("displayName")
        or _humanize_package_name(pkg.get("name", ""))
        or "Tool"
    )
    return {
        "displayName": display,
        "description": site.get("description") or pkg.get("description", ""),
        "repository": repo,
        "version": pkg.get("version", "0.0.0"),
        "license": pkg.get("license", "CC-BY-NC-ND-4.0"),
        "logo": site.get("logo"),
    }


def group_by_category(items: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for item in items:
        cat = item.get("category", "General") or "General"
        groups.setdefault(cat, []).append(item)
    # casefold: "api" and "Build" sort together, not uppercase first (#330).
    return dict(sorted(groups.items(), key=lambda kv: (kv[0].casefold(), kv[0])))


def assign_anchors(skills: list[dict], rules: list[dict], mcp_tools: list[dict]) -> None:
    """Give every skill, rule and MCP tool row its stable ``anchor`` id
    (``skill-<slug>``, ``rule-<slug>``, ``tool-<slug>``) so it can be linked
    to, for example from a catalog search hit (#323)."""
    for kind, items in ((SKILL, skills), (RULE, rules), (TOOL, mcp_tools)):
        items = [item for item in items if isinstance(item, dict)]
        names = [str(item.get("name", "")) for item in items]
        for item, anchor in zip(items, anchor_ids(kind, names)):
            item["anchor"] = anchor


_HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


def link_accent(site: dict) -> str | None:
    """The site.json ``accent`` as a link tint, or None for the Editorial
    default. Only a hex color is accepted: the value lands in a <style>
    block, where autoescaping does not stop CSS injection."""
    value = site.get("accent") if isinstance(site, dict) else None
    if isinstance(value, str) and _HEX_COLOR.fullmatch(value.strip()):
        return value.strip()
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        required=True,
        help="Path to the checked-out tool repository",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs"),
        help="Output directory (default: docs)",
    )
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    out_dir = args.out.resolve()
    template_dir = Path(__file__).parent.resolve()

    site_path = repo_root / "site.json"
    if not site_path.is_file():
        print(f"ERROR: {site_path} not found", file=sys.stderr)
        sys.exit(1)

    try:
        site = load_json(site_path)
        plugin = load_plugin_meta(repo_root, site)
        mcp_tools = load_mcp_tools(repo_root)
    except InputError as exc:
        # Name the bad file instead of a bare JSON traceback (#329).
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    skills = parse_skills(repo_root)
    rules = parse_rules(repo_root)
    assign_anchors(skills, rules, mcp_tools)
    mcp_grouped = group_by_category(mcp_tools)
    changelog = parse_changelog(repo_root)

    context = {
        "plugin": plugin,
        "site": site,
        "link_accent": link_accent(site),
        "skills": skills,
        "skill_count": len(skills),
        "rules": rules,
        "rule_count": len(rules),
        "mcp_tools": mcp_tools,
        "mcp_tool_count": len(mcp_tools),
        "mcp_grouped": mcp_grouped,
        "changelog": changelog,
        "has_changelog": len(changelog) > 0,
        "build_date": datetime.date.today().isoformat(),
    }

    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=True,
        keep_trailing_newline=True,
    )
    template = env.get_template("template.html.j2")
    html = template.render(**context)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print(f"Wrote {out_dir / 'index.html'}")

    fonts_src = template_dir / "fonts"
    fonts_dst = out_dir / "fonts"
    if fonts_src.is_dir():
        if fonts_dst.exists():
            shutil.rmtree(fonts_dst)
        shutil.copytree(fonts_src, fonts_dst)
        print(f"Copied fonts to {fonts_dst}")

    assets_src = repo_root / "assets"
    assets_dst = out_dir / "assets"
    if assets_src.is_dir():
        if assets_dst.exists():
            shutil.rmtree(assets_dst)
        shutil.copytree(assets_src, assets_dst)
        print(f"Copied assets to {assets_dst}")

    print("Done.")


if __name__ == "__main__":
    main()
