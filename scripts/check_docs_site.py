#!/usr/bin/env python3
"""Structural checks for the catalog page, run by the required "Validate docs
site" CI job (#184). Before this the job only checked that docs/index.html
existed.

Checks that the page parses, carries the elements its script and the sync
need, embeds JSON that parses, renders one table row (and one detail row with
an install step) per shown tool, loads nothing
from another origin (no CDN), references only files that exist in the repo's
assets/ (copied into the site at deploy), and that its inline scripts are valid
JavaScript (``node --check``; required in CI with ``--require-node``).

Usage: python scripts/check_docs_site.py [--root DIR] [--require-node]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.validate_registry import COUNTED_STATUSES  # noqa: E402

REQUIRED_IDS = (
    "toolsTable", "toolRows", "registry-data", "search-index", "toolSearch", "searchMeta",
    "stacks", "viewTabs", "capsView", "toolsView", "stat-repos", "stat-skills", "stat-rules",
    "stat-mcp", "emptyState", "resetFilters", "build", "standards", "standardsCount",
    "footerVersion", "buildDate", "themeToggle",
)
REQUIRED_FILES = (
    "docs/search-index.json", "docs/robots.txt", "docs/sitemap.xml",
    "docs/.well-known/security.txt",
)
# Attributes that make the browser fetch something.
_FETCHING = {("script", "src"), ("link", "href"), ("img", "src"), ("iframe", "src"),
             ("source", "src"), ("video", "src"), ("audio", "src")}
# <link> rels that make the browser fetch or connect; others (canonical,
# alternate, author) are only metadata.
_FETCHING_RELS = {"stylesheet", "preload", "modulepreload", "prefetch", "preconnect",
                  "dns-prefetch", "icon", "apple-touch-icon", "manifest"}
_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:)?//", re.IGNORECASE)
# Pages copies the repo's assets/ into the site at deploy time (pages.yml), so
# a reference to assets/<file>, relative or under the site URL, must name a
# file in assets/ or the live page shows a broken image (#288).
SITE_URL = "https://tmhsdigital.github.io/Developer-Tools-Directory/"
_ASSET_ATTRS = {"src", "href", "content"}


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.json_blocks: dict[str, str] = {}
        self.inline_scripts: list[str] = []
        self.rows = 0
        self.details = 0
        self.steps = 0
        self.external: list[str] = []
        self.assets: list[str] = []
        self._script: "tuple[str | None, bool] | None" = None
        self._buf = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        classes = (a.get("class") or "").split()
        if tag == "tr" and "row" in classes:
            self.rows += 1
        if tag == "tr" and "detail" in classes:
            self.details += 1
        if tag == "pre" and "cmd" in classes:
            self.steps += 1
        for name, value in attrs:
            if name in _ASSET_ATTRS and value:
                rel = value[len(SITE_URL):] if value.startswith(SITE_URL) else value
                if rel.startswith("assets/"):
                    self.assets.append(rel.split("?", 1)[0].split("#", 1)[0])
            if (tag, name) in _FETCHING and value and _EXTERNAL.match(value):
                # <link rel="canonical"> and friends do not load anything.
                rels = set((a.get("rel") or "").lower().split())
                if tag == "link" and not rels & _FETCHING_RELS:
                    continue
                self.external.append(f"<{tag} {name}={value!r}>")
        if tag == "script":
            if a.get("src"):
                self._script = None
            else:
                self._script = (a.get("id"), a.get("type") == "application/json")
                self._buf = ""

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            sid, is_json = self._script
            if is_json and sid:
                self.json_blocks[sid] = self._buf
            elif not is_json:
                self.inline_scripts.append(self._buf)
            self._script = None

    def handle_data(self, data):
        if self._script is not None:
            self._buf += data


def check(root: Path, require_node: bool = False) -> list[str]:
    errors: list[str] = []
    index = root / "docs" / "index.html"
    if not index.is_file():
        return ["docs/index.html is missing"]
    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            errors.append(f"{rel} is missing")

    page = _Page()
    page.feed(index.read_text(encoding="utf-8"))
    page.close()

    for elem_id in REQUIRED_IDS:
        if elem_id not in page.ids:
            errors.append(f'docs/index.html has no element with id="{elem_id}"')

    parsed: dict[str, object] = {}
    for sid in ("registry-data", "search-index"):
        if sid not in page.json_blocks:
            errors.append(f'docs/index.html has no <script id="{sid}" type="application/json"> block')
            continue
        try:
            parsed[sid] = json.loads(page.json_blocks[sid])
        except ValueError as exc:
            errors.append(f"the {sid} block is not valid JSON: {exc}")
    try:
        json.loads((root / "docs" / "search-index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"docs/search-index.json is not valid JSON: {exc}")

    registry = parsed.get("registry-data")
    if isinstance(registry, list):
        shown = sum(1 for e in registry if isinstance(e, dict)
                    and e.get("status", "active") in COUNTED_STATUSES)
        if page.rows != shown:
            errors.append(f"docs/index.html renders {page.rows} tool rows for {shown} shown tools")
        if page.details != shown:
            errors.append(f"docs/index.html renders {page.details} detail rows for {shown} shown tools")
        # Every detail row has at least one install step; the scaffold
        # command in Build a tool is one more.
        if page.steps < shown + 1:
            errors.append(f"docs/index.html renders {page.steps} install commands for {shown} shown tools")

    for ref in page.external:
        errors.append(f"docs/index.html loads a resource from another origin: {ref}")

    for ref in sorted(set(page.assets)):
        if not (root / ref).is_file():
            errors.append(f"docs/index.html references {ref}, which is not in the repo's assets/")

    if not page.inline_scripts:
        errors.append("docs/index.html has no inline page script")
    node = shutil.which("node")
    if node is None:
        if require_node:
            errors.append("node is required to syntax-check the inline scripts")
        else:
            print("warning: node not found; inline scripts not syntax-checked", file=sys.stderr)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for i, body in enumerate(page.inline_scripts):
                path = Path(tmp) / f"inline-{i}.js"
                path.write_text(body, encoding="utf-8")
                result = subprocess.run(
                    [node, "--check", str(path)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                if result.returncode != 0:
                    detail = (result.stderr.strip().splitlines() or ["syntax error"])[-1]
                    errors.append(f"inline script {i + 1} is not valid JavaScript: {detail}")
    return errors


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--require-node", action="store_true")
    args = parser.parse_args(argv)
    errors = check(args.root, args.require_node)
    for e in errors:
        print(f"::error::{e}", file=sys.stderr)
    if errors:
        return 1
    print("docs site: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
