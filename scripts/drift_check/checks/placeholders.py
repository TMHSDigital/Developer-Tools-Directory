"""Scaffold-placeholder check (opt-in, #195).

The scaffold writes TODO placeholders into every skill and rule it
generates (``description: TODO - describe this skill`` and friends). A
skill's ``description`` is what an agent reads to decide when to load it,
so a placeholder left in a shipped repo makes the skill effectively
invisible.

This check matches the exact placeholder text the scaffold writes, never a
bare ``TODO``, so real to-do notes are not flagged. It is opt-in
(``--placeholders`` on the CLI) because a freshly scaffolded repo carries
the placeholders by design (born-green). Severity:

* ``warn``: a placeholder ``description:`` in frontmatter (agents see it).
* ``info``: a placeholder in the body.
"""
from __future__ import annotations

from typing import Iterable, List, Tuple

from ..models import Finding, RepoSnapshot

NAME = "placeholders"

# (text the scaffold writes, where it appears). Kept in step with
# scaffold/generator.py by tests/test_placeholders_check.py, which renders a
# repo and expects every marker to be found.
DESCRIPTION_MARKERS: Tuple[str, ...] = (
    "description: TODO - describe this skill",
    "description: TODO - describe this rule",
)
BODY_MARKERS: Tuple[str, ...] = (
    "TODO: Add skill content here.",
    "TODO: a natural-language request that should invoke this skill",
    "TODO: Add rule content here",
)


class PlaceholdersCheck:
    name = NAME

    def run(self, snapshot: RepoSnapshot) -> Iterable[Finding]:
        if NAME in snapshot.config.skip_checks:
            return ()

        out: List[Finding] = []
        for path, fs in sorted(snapshot.files.items(), key=lambda kv: str(kv[0])):
            pragma = next((p for p in fs.pragmas if p.check_name == NAME), None)
            if pragma is not None:
                out.append(Finding(
                    repo=snapshot.slug, file=path, check=NAME, severity="info",
                    message=(
                        "skipped by drift-ignore pragma"
                        + (f" (reason: {pragma.reason})" if pragma.reason else "")
                    ),
                    code="pragma-skipped",
                ))
                continue
            text = fs.content.decode("utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), start=1):
                stripped = line.strip()
                if any(stripped.startswith(m) for m in DESCRIPTION_MARKERS):
                    out.append(Finding(
                        repo=snapshot.slug, file=path, check=NAME, severity="warn",
                        message=f"line {lineno}: scaffold placeholder description; agents use it to decide when to load this file",
                        suggested_fix="write a one-sentence description of when this applies",
                    ))
                elif any(m in stripped for m in BODY_MARKERS):
                    out.append(Finding(
                        repo=snapshot.slug, file=path, check=NAME, severity="info",
                        message=f"line {lineno}: scaffold placeholder text left in the body",
                        suggested_fix="replace the TODO with the real content",
                    ))
        return out
