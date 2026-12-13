#!/usr/bin/env python3
"""Build a registry.json entry for an existing tool repo (#183).

Reads the repo the way the rest of the meta-repo already does: the type
from its manifest (drift_check's detection), skill/rule/MCP-tool counts
from the site builder's parsers, and the description, homepage, topics,
language and license from ``gh repo view``. Every value can be overridden.

Usage:
  python scripts/register_tool.py --repo TMHSDigital/Some-Tool            # print the entry
  python scripts/register_tool.py --repo TMHSDigital/Some-Tool --local ../Some-Tool
  python scripts/register_tool.py --repo TMHSDigital/Some-Tool --write    # append + sync

Without ``--local`` the repo is shallow-cloned into a temporary directory
(public repos need no token). The printed entry is checked with
scripts/validate_registry.py; ``--write`` appends it through the scaffold's
register path, which refuses duplicates, validates the whole registry and
regenerates README, CLAUDE.md and the docs site.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT, REPO_ROOT / "site-template", REPO_ROOT / "scaffold"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import aggregate_search  # noqa: E402  (clone + MCP-tool source scan)
import generator  # noqa: E402  (shared registry-entry builder)
from build_site import _humanize_package_name, parse_rules, parse_skills  # noqa: E402
from scripts import validate_registry as v  # noqa: E402
from scripts.drift_check.snapshot import _detect_repo_type  # noqa: E402

About = Optional[dict]
Fetcher = Callable[[str], About]

# Same slug rule as the drift-check action's repos input: no part may start
# with "." (so no "..").
_REPO_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*$")
_LICENSE_MARKERS = (
    ("Attribution-NonCommercial-NoDerivatives 4.0", "CC-BY-NC-ND-4.0"),
    ("Apache License", "Apache-2.0"),
    ("MIT License", "MIT"),
)


class RegisterError(Exception):
    pass


def fetch_about(repo: str) -> About:
    """GitHub metadata for ``repo``, or None when ``gh`` cannot read it (the
    entry is then built from the checkout alone)."""
    fields = "description,homepageUrl,repositoryTopics,primaryLanguage,licenseInfo"
    try:
        result = subprocess.run(
            ["gh", "repo", "view", repo, "--json", fields],
            # gh writes UTF-8; the Windows locale code page would turn a
            # non-ASCII description into mojibake in registry.json (#308).
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"warning: gh repo view failed for {repo}: {exc}", file=sys.stderr)
        return None
    if result.returncode != 0:
        lines = (result.stderr or "").strip().splitlines()
        cause = lines[0].strip() if lines else f"gh exited {result.returncode}"
        print(f"warning: gh could not read {repo} ({cause}); using the checkout only", file=sys.stderr)
        return None
    data = json.loads(result.stdout or "{}")
    return {
        "description": (data.get("description") or "").strip(),
        "homepage": (data.get("homepageUrl") or "").strip(),
        "topics": [t["name"] for t in (data.get("repositoryTopics") or [])],
        "language": ((data.get("primaryLanguage") or {}).get("name") or "").strip(),
        "license": ((data.get("licenseInfo") or {}).get("spdxId") or "").strip(),
    }


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _license_from_files(root: Path) -> str:
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        path = root / name
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            for marker, spdx in _LICENSE_MARKERS:
                if marker in text:
                    return spdx
    return ""


def count_content(root: Path) -> dict[str, int]:
    """Skill, rule and MCP-tool counts, measured the same way as
    ``aggregate_search.py --check-counts``."""
    mcp = aggregate_search.read_mcp_tools(root)  # None when mcp-tools.json is malformed
    return {
        "skills": len(parse_skills(root)),
        "rules": len(parse_rules(root)),
        "mcpTools": len(mcp) if mcp else len(aggregate_search.scan_source_tool_names(root)),
    }


def build_entry(
    repo: str,
    root: Path,
    about: About,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    repo_type: Optional[str] = None,
    status: str = "experimental",
    category: Optional[str] = None,
    license_id: Optional[str] = None,
    language: Optional[str] = None,
    topics: Optional[list[str]] = None,
) -> dict[str, Any]:
    if not _REPO_RE.match(repo):
        raise RegisterError(f"--repo must be OWNER/NAME, got {repo!r}")
    about = about or {}
    plugin = _read_json(root / ".cursor-plugin" / "plugin.json")
    package = _read_json(root / "package.json")
    drift_cfg = _read_json(root / ".drift-check.json")

    kind = repo_type or _detect_repo_type(root)
    if kind not in v.VALID_TYPES:
        raise RegisterError(
            "could not tell the repo type (no .cursor-plugin/plugin.json or "
            "package.json); pass --type cursor-plugin or --type mcp-server"
        )

    repo_name = repo.split("/", 1)[1]
    slug = repo_name.lower()
    display = (
        name
        or plugin.get("displayName")
        or (_humanize_package_name(package["name"]) if kind == "mcp-server" and package.get("name") else "")
        or _humanize_package_name(repo_name)
    )
    desc = (
        description
        or about.get("description")
        or plugin.get("description")
        or package.get("description")
        or ""
    ).strip()
    if not desc:
        raise RegisterError("no description on GitHub or in the manifest; pass --description")

    homepage = (about.get("homepage") or "").strip()
    if (root / "mkdocs.yml").is_file() and homepage:
        pages = "mkdocs"
    elif homepage:
        pages = "static"
    else:
        pages = "none"

    lic = license_id or about.get("license") or ""
    if lic not in v.VALID_LICENSES:
        lic = _license_from_files(root) or lic
    if lic not in v.VALID_LICENSES:
        raise RegisterError(
            f"could not determine a registry license (found {lic or 'none'!r}); "
            f"pass --license with one of {sorted(v.VALID_LICENSES)}"
        )

    workflows = root / ".github" / "workflows"
    has_ci = workflows.is_dir() and any(
        p.suffix in (".yml", ".yaml") for p in workflows.iterdir()
    )

    archetype = npm = None
    if kind == "mcp-server":
        if drift_cfg.get("archetype") == "deployed-service":
            archetype = "deployed-service"
        elif str(package.get("name", "")).startswith(v.NPM_SCOPE):
            npm = package["name"]
    counts = count_content(root)
    return generator.make_entry(
        name=display,
        repo=repo,
        slug=slug,
        description=desc,
        repo_type=kind,
        homepage=homepage,
        skills=counts["skills"],
        rules=counts["rules"],
        mcp_tools=counts["mcpTools"],
        topics=list(topics if topics is not None else (about.get("topics") or plugin.get("keywords") or [])),
        status=status,
        license_id=lic,
        category=category,
        language=language or about.get("language"),
        pages_type=pages,
        has_ci=has_ci,
        archetype=archetype,
        npm=npm,
    )


def _parse(argv: Optional[list[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--repo", required=True, help="OWNER/NAME on GitHub")
    p.add_argument("--local", type=Path, help="existing checkout to read instead of cloning")
    p.add_argument("--write", action="store_true",
                   help="append to registry.json and regenerate the derived files")
    p.add_argument("--registry-root", type=Path, default=REPO_ROOT,
                   help="meta-repo root holding registry.json (default: this checkout)")
    p.add_argument("--name")
    p.add_argument("--description")
    p.add_argument("--type", dest="repo_type", choices=sorted(v.VALID_TYPES))
    p.add_argument("--status", choices=list(v.STATUSES), default="experimental",
                   help="lifecycle status (standards/lifecycle.md); default experimental")
    p.add_argument("--category", choices=list(v.CATEGORIES))
    p.add_argument("--license", dest="license_id", choices=sorted(v.VALID_LICENSES))
    p.add_argument("--language")
    p.add_argument("--topics", help="comma-separated; default: the GitHub topics")
    return p.parse_args(argv)


def main(argv: Optional[list[str]] = None, fetch: Fetcher = fetch_about) -> int:
    args = _parse(argv)
    topics = [t.strip() for t in args.topics.split(",") if t.strip()] if args.topics else None
    with contextlib.ExitStack() as stack:
        if args.local:
            root = args.local.resolve()
            if not root.is_dir():
                print(f"error: --local {root} is not a directory", file=sys.stderr)
                return 2
        else:
            tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="register-")))
            stack.callback(aggregate_search._rmtree, tmp / "repo")
            root = tmp / "repo"
            if not aggregate_search._shallow_clone(args.repo, root):
                print(f"error: could not clone {args.repo}; pass --local", file=sys.stderr)
                return 2
        try:
            entry = build_entry(
                args.repo, root, fetch(args.repo),
                name=args.name, description=args.description, repo_type=args.repo_type,
                status=args.status, category=args.category, license_id=args.license_id,
                language=args.language, topics=topics,
            )
        except RegisterError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    errors = v.validate([entry])
    if errors:
        print(json.dumps(entry, indent=2), file=sys.stderr)
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        return 1
    if not args.write:
        print(json.dumps(entry, indent=2, ensure_ascii=False))
        return 0

    import generator  # scaffold/generator.py: the one registration path

    try:
        generator.register_in_registry(args.registry_root.resolve(), entry)
    except generator.ScaffoldError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
