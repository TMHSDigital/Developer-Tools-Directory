#!/usr/bin/env python3
"""The meta repo's one feat/fix rule: which commits need a release (#318).

A commit (or PR title) needs a VERSION bump when its subject is a
conventional ``feat:`` or ``fix:`` (any scope, optional ``!``), unless
``[skip version]`` appears anywhere in its subject or body. Both the
``version-bump-check`` PR gate in validate.yml and the "already released"
guard in release.yml call this script, so the rule lives in one place.

Usage:
    python3 scripts/feat_fix_commits.py RANGE [--title=TITLE] [--verbose]

Prints one line per feat/fix commit in RANGE (``git log`` syntax, for example
``v1.2.0..HEAD``) that needs a release, as ``  <sha7> <subject>``; a PR title
given with ``--title`` that needs one is printed as ``  PR title <title>``.
Nothing is printed when nothing needs a release. ``--verbose`` also writes
every commit's verdict (need, skip, ok) to stderr for the job log. Pass the
title as ``--title=...`` so a title starting with ``-`` is not read as a flag.

Exit status: 0 on success whatever the verdict, 2 when git fails.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass

SKIP_MARKER = "[skip version]"
FEAT_FIX = re.compile(r"(feat|fix)(\([^)\n]*\))?!?:", re.IGNORECASE)

# Unit and record separators: NUL would be stripped by bash, and a newline
# would split multi-line bodies (DTD#24, #160).
_FIELD = "\x1f"
_RECORD = "\x1e"


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str = ""


def classify(subject: str, body: str = "") -> str:
    """Return "skip", "need" or "ok" for one commit message or PR title."""
    if SKIP_MARKER in subject or SKIP_MARKER in body:
        return "skip"
    if FEAT_FIX.match(subject):
        return "need"
    return "ok"


def parse_log(raw: str) -> list[Commit]:
    """Parse ``git log --pretty=format:%H%x1f%s%x1f%b%x1e`` output."""
    commits = []
    for record in raw.split(_RECORD):
        record = record.lstrip("\n")
        if not record:
            continue
        sha, _, rest = record.partition(_FIELD)
        subject, _, body = rest.partition(_FIELD)
        commits.append(Commit(sha=sha, subject=subject, body=body))
    return commits


def read_commits(rev_range: str) -> list[Commit]:
    raw = subprocess.run(
        ["git", "log", rev_range, "--pretty=format:%H%x1f%s%x1f%b%x1e"],
        check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    return parse_log(raw)


def needing_release(commits: list[Commit], title: str | None = None,
                    log=None) -> list[str]:
    """Lines naming the title and commits that need a release; ``log``, when
    given, is called with a verdict line for each one checked."""
    needed = []
    entries = []
    if title is not None:
        entries.append(("PR title", title, ""))
    entries.extend((c.sha[:7], c.subject, c.body) for c in commits)
    for label, subject, body in entries:
        verdict = classify(subject, body)
        if log is not None:
            note = "  (opted out with [skip version])" if verdict == "skip" else ""
            log(f"{verdict:<5} | {label} | {subject}{note}")
        if verdict == "need":
            needed.append(f"  {label} {subject}")
    return needed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("range", help="git log revision range, e.g. v1.2.0..HEAD")
    parser.add_argument("--title", help="PR title, checked like a commit subject")
    parser.add_argument("--verbose", action="store_true",
                        help="write every verdict to stderr")
    args = parser.parse_args(argv)
    try:
        commits = read_commits(args.range)
    except subprocess.CalledProcessError as exc:
        print(f"::error::git log {args.range} failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    log = (lambda line: print(line, file=sys.stderr)) if args.verbose else None
    for line in needing_release(commits, args.title, log):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
