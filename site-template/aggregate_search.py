#!/usr/bin/env python3
"""Build a full-text search index for the directory catalog site.

Reads registry.json and, for each tool with a local checkout, extracts
skill names, rule names, and MCP tool names using the parsers from
build_site.py. Outputs a JSON search index to docs/search-index.json.
"""

import argparse
import contextlib
import functools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from build_site import load_json, load_mcp_tools, parse_rules, parse_skills

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from scripts import sync_from_registry as sync  # noqa: E402  (one search-index builder, #170)

# Fallback extraction for repos that ship no mcp-tools.json manifest: read
# tool names straight from the server source. Python FastMCP servers use
# ``@mcp.tool()`` on a function; TypeScript servers call
# ``server.tool("name", ...)`` or ``server.registerTool("name", ...)``.
_PY_TOOL_RE = re.compile(
    # Decorator arguments may nest one level of parentheses, e.g.
    # @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True)); a bare
    # @mcp.tool without parentheses also registers a tool.
    r"@\w+\.tool(?:\((?P<args>(?:[^()]|\([^()]*\))*)\))?\s*(?:async\s+)?def\s+(?P<fn>\w+)"
)
_PY_NAME_ARG_RE = re.compile(r"name\s*=\s*['\"]([^'\"]+)['\"]")
_TS_TOOL_RE = re.compile(r"\.(?:registerTool|tool)\(\s*['\"]([A-Za-z0-9_.-]+)['\"]")
# registerTool(TOOL, ...) where the same file declares const TOOL = "name".
_TS_TOOL_IDENT_RE = re.compile(r"\.(?:registerTool|tool)\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,")
_TS_CONST_RE = re.compile(r"\bconst\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*['\"]([A-Za-z0-9_.-]+)['\"]")
_SKIP_DIRS = {"node_modules", "dist", "build", ".git", "tests", "test", "__tests__"}


def _iter_sources(root: Path, suffix: str):
    for path in root.rglob(f"*{suffix}"):
        if _SKIP_DIRS.intersection(part.lower() for part in path.relative_to(root).parts):
            continue
        if path.name.endswith((".test.ts", ".spec.ts", ".d.ts")):
            continue
        yield path


def scan_source_tool_names(repo_root: Path) -> list[str]:
    """Best-effort tool names from server source, sorted and de-duplicated."""
    names: set[str] = set()
    py_root = repo_root / "mcp-server"
    if py_root.is_dir():
        for path in _iter_sources(py_root, ".py"):
            text = path.read_text(encoding="utf-8", errors="replace")
            for m in _PY_TOOL_RE.finditer(text):
                explicit = _PY_NAME_ARG_RE.search(m.group("args") or "")
                names.add(explicit.group(1) if explicit else m.group("fn"))
    for ts_root in (repo_root / "src", repo_root / "mcp-server" / "src"):
        if ts_root.is_dir():
            for path in _iter_sources(ts_root, ".ts"):
                text = path.read_text(encoding="utf-8", errors="replace")
                names.update(_TS_TOOL_RE.findall(text))
                consts = dict(_TS_CONST_RE.findall(text))
                names.update(consts[i] for i in _TS_TOOL_IDENT_RE.findall(text) if i in consts)
    return sorted(names)


@functools.lru_cache(maxsize=None)
def _read_mcp_tools_cached(repo_root: str) -> "tuple[dict, ...] | None":
    path = Path(repo_root) / "mcp-tools.json"
    try:
        tools = tuple(load_mcp_tools(Path(repo_root)))
    except (ValueError, OSError) as exc:
        # One hand-edited or truncated file must not abort the refresh or
        # the count check for the whole fleet (#267).
        print(f"warning: {path} is not valid JSON ({exc}); skipping its tool names", file=sys.stderr)
        return None
    # Valid JSON in the wrong shape is just as fatal downstream (#273).
    if not all(isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"] for t in tools):
        print(
            f"warning: {path} has an entry that is not an object with a name; skipping its tool names",
            file=sys.stderr,
        )
        return None
    return tools


def read_mcp_tools(repo_root: Path) -> "list[dict] | None":
    """mcp-tools.json entries: [] when the file is absent, None (with one
    warning per repo) when it cannot be read or parsed."""
    tools = _read_mcp_tools_cached(str(repo_root))
    return None if tools is None else list(tools)


def build_index(
    registry_path: Path,
    repo_dirs: dict[str, Path],
    existing: dict[str, dict] | None = None,
) -> list[dict]:
    """Build search index entries from registry + local repo data.

    The entries come from the same builder ``sync_from_registry`` uses
    (``build_search_index``), so the two can never disagree on fields or
    defaults (#170). Skill/rule/MCP-tool names are then overwritten only
    for repos with a local checkout; everything else keeps the names from
    *existing* (a prior index keyed by slug), so a partial refresh does not
    discard data scanned earlier.
    """
    registry = load_json(registry_path)
    index = sync.build_search_index(registry, existing or {})

    for entry in index:
        repo_root = repo_dirs.get(entry["slug"])
        if not (repo_root and repo_root.is_dir()):
            continue
        entry["skills"] = [s["name"] for s in parse_skills(repo_root)]
        entry["rules"] = [r["name"] for r in parse_rules(repo_root)]
        mcp_tools = read_mcp_tools(repo_root)
        if mcp_tools is None:
            pass  # unreadable manifest: keep the names from the prior index
        elif mcp_tools:
            entry["mcpTools"] = [t["name"] for t in mcp_tools]
        else:
            entry["mcpTools"] = scan_source_tool_names(repo_root)

    return index


COUNT_FIELDS = ("skills", "rules", "mcpTools")


def _checkable_fields(repo_root: Path) -> tuple[str, ...]:
    """Skills and rules are always counted from the checkout. MCP tools are
    only authoritative when the repo declares them in mcp-tools.json; the
    source scan is a best-effort fallback for search and can miss tools
    registered through computed names."""
    if read_mcp_tools(repo_root):
        return COUNT_FIELDS
    return ("skills", "rules")


def count_mismatches(registry: list[dict], index: list[dict], repo_dirs: dict[str, Path]) -> list[str]:
    """Registry counts that disagree with what a real checkout contains.

    Only slugs with a checkout in *repo_dirs* are compared: an index entry
    carried over from a previous run says nothing about the repo today.
    """
    by_slug = {e["slug"]: e for e in index}
    problems = []
    for tool in registry:
        slug = tool.get("slug", "")
        root = repo_dirs.get(slug)
        if root is None or not root.is_dir() or slug not in by_slug:
            continue
        for field in _checkable_fields(root):
            actual = len(by_slug[slug][field])
            if tool.get(field) != actual:
                problems.append(f"{slug}: {field} is {tool.get(field)} in registry.json, repo has {actual}")
    return problems


def write_counts(registry_path: Path, index: list[dict], repo_dirs: dict[str, Path]) -> int:
    """Set registry counts of scanned repos to the scanned list lengths (MCP
    tools only where mcp-tools.json exists). Returns fields changed."""
    registry = load_json(registry_path)
    by_slug = {e["slug"]: e for e in index}
    changed = 0
    for tool in registry:
        slug = tool.get("slug", "")
        root = repo_dirs.get(slug)
        if root is None or not root.is_dir() or slug not in by_slug:
            continue
        for field in _checkable_fields(root):
            actual = len(by_slug[slug][field])
            if tool.get(field) != actual:
                tool[field] = actual
                changed += 1
    if changed:
        registry_path.write_text(
            json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry",
        type=Path,
        default=Path(__file__).parent.parent / "registry.json",
        help="Path to registry.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).parent.parent / "docs" / "search-index.json",
        help="Output path for the search index JSON",
    )
    parser.add_argument(
        "--repo-dir",
        type=Path,
        action="append",
        default=[],
        help="Path to a local tool repo checkout (can be repeated)",
    )
    parser.add_argument(
        "--scan",
        type=Path,
        help="Parent directory to auto-discover repo checkouts (siblings of the directory repo)",
    )
    parser.add_argument(
        "--clone",
        action="store_true",
        help=(
            "Shallow-clone every registry repo not found via --repo-dir/--scan "
            "into a temp directory (public repos, no token). Gives a complete, "
            "current index without a local fleet checkout."
        ),
    )
    parser.add_argument(
        "--check-counts",
        action="store_true",
        help=(
            "exit 1 when a scanned repo's skill/rule/MCP-tool count differs from "
            "registry.json (only repos with a real checkout are compared); exit 2 "
            "when --clone could not check out a registry repo"
        ),
    )
    parser.add_argument(
        "--write-counts",
        action="store_true",
        help="update registry.json counts for scanned repos (then run scripts/sync_from_registry.py)",
    )
    args = parser.parse_args()
    with contextlib.ExitStack() as stack:
        sys.exit(_run(args, stack))


CLONE_TIMEOUT_SECONDS = 300


def _remove_readonly(func, path, _exc) -> None:
    """rmtree error hook: git pack files are read-only on Windows, so clear
    the bit and retry once (same approach as drift_check.snapshot)."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _rmtree(path: Path) -> None:
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_remove_readonly)
    else:  # pragma: no cover - older interpreters
        shutil.rmtree(path, onerror=_remove_readonly)


def _shallow_clone(repo: str, dest: Path) -> bool:
    """Clone ``owner/name`` at depth 1. Returns False (with a warning) on
    failure, including a timeout or a missing git, so one unreachable repo
    does not abort the whole index."""
    try:
        result = subprocess.run(
            ["git", "clone", "--quiet", "--depth", "1", f"https://github.com/{repo}.git", str(dest)],
            capture_output=True,
            text=True,
            # Only stderr is read; decode it as UTF-8, not the Windows code page (#308).
            encoding="utf-8",
            errors="replace",
            timeout=CLONE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        print(f"warning: clone timed out after {CLONE_TIMEOUT_SECONDS}s for {repo}", file=sys.stderr)
        return False
    except OSError as exc:
        print(f"warning: clone could not start for {repo}: {exc}", file=sys.stderr)
        return False
    if result.returncode != 0:
        print(f"warning: clone failed for {repo}: {result.stderr.strip()}", file=sys.stderr)
        return False
    return True


def _run(args: argparse.Namespace, stack: contextlib.ExitStack) -> int:

    repo_dirs: dict[str, Path] = {}

    for d in args.repo_dir:
        resolved = d.resolve()
        if resolved.is_dir():
            slug = resolved.name.lower()
            repo_dirs[slug] = resolved

    if args.scan and args.scan.is_dir():
        registry = load_json(args.registry)
        repo_names = {}
        for tool in registry:
            repo_name = tool["repo"].split("/")[-1]
            repo_names[repo_name.lower()] = tool["slug"]

        for child in args.scan.iterdir():
            if child.is_dir():
                slug = repo_names.get(child.name.lower())
                if slug and slug not in repo_dirs:
                    repo_dirs[slug] = child

    # Registry repos --clone could not check out: their search data and
    # counts were not refreshed this run (#306).
    not_checked_out: list[str] = []
    if args.clone:
        tmp_root = Path(tempfile.mkdtemp(prefix="dtd-search-"))
        stack.callback(_rmtree, tmp_root)
        for tool in load_json(args.registry):
            slug = tool["slug"]
            if slug in repo_dirs:
                continue
            dest = tmp_root / slug
            if _shallow_clone(tool["repo"], dest):
                repo_dirs[slug] = dest
            else:
                not_checked_out.append(tool["repo"])
        _report_not_checked_out(not_checked_out)

    existing: dict[str, dict] = {}
    if args.out.is_file():
        try:
            for e in load_json(args.out):
                if isinstance(e, dict) and e.get("slug"):
                    existing[e["slug"]] = e
        except (ValueError, OSError):
            existing = {}

    index = build_index(args.registry, repo_dirs, existing)
    scanned = {slug for slug, path in repo_dirs.items() if path.is_dir()}
    no_manifest = sorted(s for s in scanned if not read_mcp_tools(repo_dirs[s]))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Written by sync_from_registry's own renderer, byte-for-byte what sync
    # would write for the same index.
    args.out.write_text(sync.render_search_index(index) + "\n", encoding="utf-8", newline="\n")
    # docs/index.html embeds a copy of the search index. When the real
    # catalog index is refreshed, update that copy too so the required
    # "Registry sync check" stays clean (#170).
    catalog_root = args.out.resolve().parent.parent
    if (
        args.out.name == "search-index.json"
        and args.out.resolve().parent.name == "docs"
        and (catalog_root / "docs" / "index.html").is_file()
        and args.registry.resolve() == (catalog_root / "registry.json").resolve()
    ):
        sync.sync_index(load_json(args.registry), False, catalog_root)

    total_skills = sum(len(e["skills"]) for e in index)
    total_rules = sum(len(e["rules"]) for e in index)
    total_mcp = sum(len(e["mcpTools"]) for e in index)
    print(f"Wrote {args.out} ({len(index)} tools, {total_skills} skills, {total_rules} rules, {total_mcp} MCP tools)")

    if args.write_counts:
        changed = write_counts(args.registry, index, repo_dirs)
        print(f"Updated {changed} count field(s) in {args.registry}; run scripts/sync_from_registry.py")
    if args.check_counts:
        problems = count_mismatches(load_json(args.registry), index, repo_dirs)
        for line in problems:
            print(f"::error::{line}", file=sys.stderr)
        if no_manifest:
            print("mcpTools not checked (no mcp-tools.json): " + ", ".join(no_manifest))
        total = len(load_json(args.registry))
        print(f"Count check: compared {len(scanned)} of {total} repo(s), {len(problems)} mismatch(es)")
        if not_checked_out:
            # A clone failure must not pass as a clean check (#306).
            print(
                f"::error::count check incomplete: {len(not_checked_out)} repo(s) could not be "
                "checked out: " + ", ".join(not_checked_out),
                file=sys.stderr,
            )
            return 2
        return 1 if problems else 0
    return 0


def _report_not_checked_out(repos: list[str]) -> None:
    """One ``::warning::`` per repo that could not be cloned, plus a list in
    the Actions run summary when there is one."""
    for repo in repos:
        print(f"::warning::could not check out {repo}; its search data and counts were not refreshed", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not (repos and summary):
        return
    lines = ["### Repos not refreshed", "", "These repos could not be cloned; their data is from the previous run:", ""]
    lines += [f"- `{repo}`" for repo in repos]
    with open(summary, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n\n")


if __name__ == "__main__":
    main()
