#!/usr/bin/env python3
"""Report drift between registry.json and each tool repo's GitHub About
section (description, homepage, topics). Report-only: it never edits a
repo, because applying changes needs an admin-scoped token per repo.

Usage:
  python scripts/check_fleet_about.py            # human-readable report
  python scripts/check_fleet_about.py --json     # machine-readable
  python scripts/check_fleet_about.py --strict   # exit 1 when anything drifts
  python scripts/check_fleet_about.py --wording  # also show description wording diffs
  python scripts/check_fleet_about.py --commands # also print the gh repo edit fixes

Exit codes: 0 report printed, 1 drift with --strict, 2 no repository could
be read (gh failure, not drift).

Requires the GitHub CLI (`gh`) authenticated with read access.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

try:
    from scripts.validate_registry import COUNTED_STATUSES
except ImportError:  # run as python scripts/check_fleet_about.py
    from validate_registry import COUNTED_STATUSES  # type: ignore

REPO_ROOT = Path(__file__).resolve().parent.parent

Fetcher = Callable[[str], "dict[str, Any] | None"]

UNREADABLE = "could not read repository"


def _first_line(text: str) -> str:
    lines = (text or "").strip().splitlines()
    return lines[0].strip() if lines else ""


def fetch_repo(repo: str) -> "dict[str, Any] | None":
    """Live About fields for ``repo``, or ``{"error": cause}`` when they
    cannot be read. A timeout or a missing ``gh`` counts as unreadable for
    that repo instead of aborting the whole report; the cause (gh's first
    stderr line) is kept so an expired token or a rate limit is not mistaken
    for drift (#328)."""
    try:
        result = subprocess.run(
            ["gh", "repo", "view", repo, "--json", "description,homepageUrl,repositoryTopics"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"warning: gh repo view failed for {repo}: {exc}", file=sys.stderr)
        return {"error": str(exc)}
    if result.returncode != 0:
        cause = _first_line(result.stderr) or f"gh exited {result.returncode}"
        print(f"warning: gh repo view failed for {repo}: {cause}", file=sys.stderr)
        return {"error": cause}
    data = json.loads(result.stdout or "{}")
    return {
        "description": (data.get("description") or "").strip(),
        "homepage": (data.get("homepageUrl") or "").strip(),
        "topics": sorted(t["name"] for t in (data.get("repositoryTopics") or [])),
    }


_COUNT_PATTERNS = {
    "skills": re.compile(r"(\d+)\s+(?:AI\s+)?skills\b", re.IGNORECASE),
    "rules": re.compile(r"(\d+)\s+rules\b", re.IGNORECASE),
    "mcpTools": re.compile(r"(\d+)\s+(?:MCP\s+)?tools\b", re.IGNORECASE),
}


def stale_counts(entry: dict[str, Any], description: str) -> list[str]:
    """Counts quoted in a GitHub description that contradict the registry."""
    out = []
    for field, pattern in _COUNT_PATTERNS.items():
        for match in pattern.finditer(description):
            quoted = int(match.group(1))
            actual = int(entry.get(field) or 0)
            if actual and quoted != actual:
                out.append(f"description says {match.group(0)!r} but registry has {field}={actual}")
    return out


def compare(entry: dict[str, Any], live: "dict[str, Any] | None", *, wording: bool = False) -> list[str]:
    """Human-readable differences between a registry entry and live About data.

    Always flagged: unreadable repo, empty description or topics, counts in
    the description that contradict the registry, homepage mismatch, and
    registry topics missing on GitHub. Wording differences are only reported
    with ``wording=True``; GitHub descriptions are often deliberately richer."""
    if live is None:
        return [f"{UNREADABLE} (missing, private, or no access)"]
    if "error" in live:
        return [f"{UNREADABLE}: {live['error']}"]
    diffs = []
    if not live["description"]:
        diffs.append("GitHub description is empty")
    else:
        diffs.extend(stale_counts(entry, live["description"]))
        if wording and live["description"] != entry.get("description", "").strip():
            diffs.append(
                "description differs:\n"
                f"      registry: {entry.get('description', '')}\n"
                f"      github:   {live['description']}"
            )
    want_home = (entry.get("homepage") or "").rstrip("/")
    if want_home and live["homepage"].rstrip("/") != want_home:
        diffs.append(f"homepage differs: registry {want_home!r}, github {live['homepage']!r}")
    want_topics = sorted(entry.get("topics") or [])
    if not live["topics"]:
        diffs.append("GitHub topics are empty")
    else:
        missing = sorted(set(want_topics) - set(live["topics"]))
        if missing:
            diffs.append(f"topics in registry but not on GitHub: {', '.join(missing)}")
    return diffs


def fix_command(entry: dict[str, Any], live: "dict[str, Any] | None", *, wording: bool = False) -> str:
    """The ``gh repo edit`` command that sets the drifted About fields to the
    registry's values, or "" when nothing can be fixed (no drift, or the repo
    could not be read). Print-only: the script never runs it (#362)."""
    if live is None or "error" in live:
        return ""
    args = []
    want_desc = (entry.get("description") or "").strip()
    desc_drift = not live["description"] or bool(stale_counts(entry, live["description"])) or (
        wording and live["description"] != want_desc
    )
    if want_desc and desc_drift:
        args += ["--description", want_desc]
    want_home = (entry.get("homepage") or "").rstrip("/")
    if want_home and live["homepage"].rstrip("/") != want_home:
        args += ["--homepage", entry["homepage"]]
    for topic in sorted(set(entry.get("topics") or []) - set(live["topics"])):
        args += ["--add-topic", topic]
    if not args:
        return ""
    return shlex.join(["gh", "repo", "edit", entry["repo"], *args])


def check(
    entries: list[dict[str, Any]],
    fetch: "Fetcher | None" = None,
    *,
    wording: bool = False,
    commands: "dict[str, str] | None" = None,
) -> dict[str, list[str]]:
    """Drift per repo. When ``commands`` is a dict it is filled with the fix
    command for each drifted repo that has one."""
    fetch = fetch or fetch_repo
    report = {}
    for entry in entries:
        if entry.get("status", "active") not in COUNTED_STATUSES:
            continue
        live = fetch(entry["repo"])
        diffs = compare(entry, live, wording=wording)
        if diffs:
            report[entry["repo"]] = diffs
            cmd = fix_command(entry, live, wording=wording)
            if commands is not None and cmd:
                commands[entry["repo"]] = cmd
    return report


def all_unreadable(entries: list[dict[str, Any]], report: dict[str, list[str]]) -> bool:
    """True when every checked repo failed to read: a tool failure (bad
    token, rate limit, no network), not fleet-wide drift."""
    checked = [e["repo"] for e in entries if e.get("status", "active") in COUNTED_STATUSES]
    return bool(checked) and all(
        report.get(repo, [""])[0].startswith(UNREADABLE) for repo in checked
    )


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", type=Path, default=REPO_ROOT / "registry.json")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--strict", action="store_true", help="exit 1 when any repo drifts")
    parser.add_argument("--wording", action="store_true", help="also report description wording differences")
    parser.add_argument(
        "--commands",
        action="store_true",
        help="also print one `gh repo edit` command per drifted repo (printed, never run)",
    )
    args = parser.parse_args(argv)

    entries = json.loads(args.registry.read_text(encoding="utf-8"))
    commands: dict[str, str] = {}
    report = check(entries, wording=args.wording, commands=commands)
    if all_unreadable(entries, report):
        causes = sorted({diffs[0] for diffs in report.values()})
        print(f"error: could not read any repository; first cause: {causes[0]}", file=sys.stderr)
        return 2
    if args.json:
        payload: Any = {"report": report, "commands": commands} if args.commands else report
        print(json.dumps(payload, indent=2))
    elif not report:
        print(f"All {len(entries)} repos match registry.json.")
    else:
        for repo, diffs in report.items():
            print(f"{repo}:")
            for d in diffs:
                print(f"  - {d}")
        print(f"\n{len(report)} of {len(entries)} repos differ from registry.json.")
        if args.commands and commands:
            print("\nCommands that set the About fields to the registry values:")
            for cmd in commands.values():
                print(cmd)
    return 1 if (args.strict and report) else 0


if __name__ == "__main__":
    sys.exit(main())
