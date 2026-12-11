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


def load_json(path: Path) -> dict | list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Extract YAML frontmatter and return (metadata_dict, body_after_frontmatter)."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_idx = i
            break

    if end_idx is None:
        return {}, text

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" in line and not line.strip().startswith("-"):
            key, _, val = line.partition(":")
            meta[key.strip().lower()] = val.strip()

    body = "".join(lines[end_idx + 1:])
    return meta, body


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

        text = skill_file.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)

        name = meta.get("name", "").replace("-", " ").replace("_", " ").title()
        if not name:
            name = skill_dir.name.replace("-", " ").replace("_", " ").title()
        description = meta.get("description", "")[:200]

        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                description = stripped[:200]
                break

        if not name or name == skill_dir.name.replace("-", " ").replace("_", " ").title():
            for line in body.splitlines():
                stripped = line.strip()
                if re.match(r"^#\s+\S", stripped):
                    name = re.sub(r"^#+\s*", "", stripped)
                    break

        fm_lines = text.splitlines()
        tools = _extract_tools_from_frontmatter(fm_lines)
        triggers = _extract_trigger_section(body)

        results.append({
            "name": name,
            "description": description,
            "category": skill_dir.name,
            "tools": tools,
            "triggers": triggers,
        })

    return results


def _frontmatter_value(text: str, key: str) -> str:
    """Value of *key* in the leading frontmatter block, as display text.

    Handles both an inline value (``globs: ["**/*.ts", "**/*.tsx"]``) and a
    YAML list on the following lines (``globs:`` then ``  - "**/*.ts"``),
    which ``parse_frontmatter`` does not keep. Quotes and brackets are
    stripped and list items are joined with ``, ``.
    """
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    block = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        block.append(line)
    for i, line in enumerate(block):
        k, sep, val = line.partition(":")
        if not sep or k.strip().lower() != key or line[:1].isspace():
            continue
        val = val.strip()
        if val:
            items = val.strip("[]").split(",") if val.startswith("[") else [val]
        else:
            items = []
            for follow in block[i + 1:]:
                stripped = follow.strip()
                if not stripped.startswith("- "):
                    break
                items.append(stripped[2:])
        cleaned = [it.strip().strip("'\"").strip() for it in items]
        return ", ".join(it for it in cleaned if it)
    return ""


def parse_rules(repo_root: Path) -> list[dict]:
    rules_dir = repo_root / "rules"
    if not rules_dir.is_dir():
        return []

    results = []
    for rule_file in sorted(rules_dir.iterdir()):
        if rule_file.suffix not in (".mdc", ".md"):
            continue

        text = rule_file.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)

        name = rule_file.stem.replace("-", " ").replace("_", " ").title()
        # Key order in the frontmatter does not matter (#158: globs after
        # description used to be dropped).
        description = meta.get("description", "").strip().strip("'\"")[:200]
        scope = _frontmatter_value(text, "globs") or _frontmatter_value(text, "scope")
        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    description = stripped[:200]
                    break

        results.append({
            "name": name,
            "description": description,
            "scope": scope,
        })

    return results


def parse_changelog(repo_root: Path, max_entries: int = 2) -> list[dict]:
    """Parse a Keep-a-Changelog formatted CHANGELOG.md.

    Returns up to *max_entries* release entries (skipping ``[Unreleased]``),
    each as ``{ version, date, sections: [{ heading, items }] }``.
    """
    changelog_path = repo_root / "CHANGELOG.md"
    if not changelog_path.is_file():
        return []

    text = changelog_path.read_text(encoding="utf-8", errors="replace")
    entries: list[dict] = []
    current_entry: dict | None = None
    current_section: dict | None = None

    for line in text.splitlines():
        heading_match = re.match(r"^##\s+\[(.+?)\](?:\s*-\s*(.+))?", line)
        if heading_match:
            version = heading_match.group(1)
            date = (heading_match.group(2) or "").strip()
            if current_entry is not None:
                if current_section:
                    current_entry["sections"].append(current_section)
                entries.append(current_entry)
                if len(entries) >= max_entries:
                    # Return here: falling through to the post-loop flush
                    # appended the last section a second time (#158).
                    return entries
            current_section = None
            if version.lower() == "unreleased":
                # Skip [Unreleased] and everything under it, wherever it is.
                current_entry = None
                continue
            current_entry = {"version": version, "date": date, "sections": []}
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


def _humanize_package_name(name: str) -> str:
    """Turn an npm package name into a display name. ``@tmhs/screencast-mcp``
    becomes ``Screencast MCP``."""
    base = name.split("/")[-1] if name else ""
    words = [w for w in base.replace("_", "-").split("-") if w]
    return " ".join(w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in words)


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
    return dict(sorted(groups.items()))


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

    site = load_json(site_path)
    plugin = load_plugin_meta(repo_root, site)

    skills = parse_skills(repo_root)
    rules = parse_rules(repo_root)
    mcp_tools = load_mcp_tools(repo_root)
    mcp_grouped = group_by_category(mcp_tools)
    changelog = parse_changelog(repo_root)

    context = {
        "plugin": plugin,
        "site": site,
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
