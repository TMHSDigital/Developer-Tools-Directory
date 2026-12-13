"""Workflow-content check (opt-in, #207).

``required-workflows`` only checks that scaffold workflows exist. This check
compares their content with what the scaffold renders today for the repo's
type, so a template fix (a hardened release or publish workflow, say) can be
rolled out to the fleet and verified.

It is opt-in (``--workflow-content`` on the CLI) and reports ``info``
findings only, so it never fails a tool repo's CI or opens the sticky issue.
Run it with ``--all --workflow-content --verbose`` to see which repos still
carry an older copy of each workflow.

Comparison rules:

* Only workflows the scaffold generates for the repo's type are compared.
  A missing workflow is the ``required-workflows`` check's job.
* Full-line comments, blank lines and trailing whitespace are ignored.
* Version pins are ignored: ``uses: actions/x@vN``, the meta composite
  actions' ``@vX.Y``, and ``meta-repo-ref`` / ``ref`` values of the form
  ``vX.Y``. Pins move with every meta release and with Dependabot; this
  check is about structure.
* A cursor-plugin may or may not ship the optional Python MCP server, which
  the snapshot cannot see, so both renders are compared and the closer one
  wins.
"""
from __future__ import annotations

import difflib
import re
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from ..models import Finding, RepoSnapshot


NAME = "workflow-content"
META_ROOT = Path(__file__).resolve().parents[3]

# (repo_type, has_mcp, deployed_service) -> {workflow filename: text}
Renderer = Callable[[str, bool, bool], Dict[str, str]]

_PIN_RULES: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(uses:\s*actions/[\w.-]+)@v\d+(?:\.\d+)*"), r"\1@vN"),
    (re.compile(r"(/\.github/actions/[\w.-]+)@v\d+(?:\.\d+)*"), r"\1@vN"),
    (re.compile(r"((?:meta-repo-ref|ref):\s*)v\d+(?:\.\d+)*\s*$"), r"\1vN"),
)


def normalize(text: str) -> List[str]:
    """Lines that matter for a structural comparison."""
    out: List[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for pattern, repl in _PIN_RULES:
            line = pattern.sub(repl, line)
        out.append(line)
    return out


def _import_generator():
    """``scaffold.generator``, the one module name every caller uses (#316),
    so there is a single ``ScaffoldError`` class. Needs Jinja2."""
    if str(META_ROOT) not in sys.path:
        sys.path.insert(0, str(META_ROOT))
    from scaffold import generator  # type: ignore

    return generator


@lru_cache(maxsize=None)
def _render_cached(repo_type: str, has_mcp: bool, deployed_service: bool) -> Tuple[Tuple[str, str], ...]:
    generator = _import_generator()

    with tempfile.TemporaryDirectory(prefix="drift-wf-") as tmp:
        repo = generator.generate_repo(
            name="Workflow Content Probe",
            description="drift-check workflow-content reference render",
            repo_type=repo_type,
            mcp_server=has_mcp,
            deployed_service=deployed_service,
            output=tmp,
            register=False,
            verbose=False,
        )
        wf_dir = Path(repo) / ".github" / "workflows"
        return tuple(
            (p.name, p.read_text(encoding="utf-8"))
            for p in sorted(wf_dir.glob("*.yml"))
        )


def _scaffold_errors() -> Tuple[type, ...]:
    """The generator's ScaffoldError (a malformed meta VERSION, for example),
    or nothing when the scaffold cannot be imported at all (#301)."""
    try:
        generator = _import_generator()
    except ImportError:
        return ()
    return (generator.ScaffoldError,)


def render_scaffold_workflows(repo_type: str, has_mcp: bool, deployed_service: bool) -> Dict[str, str]:
    return dict(_render_cached(repo_type, has_mcp, deployed_service))


def _first_difference(expected: List[str], actual: List[str]) -> str:
    """First hunk, as ``scaffold: <line>; repo: <line>`` (either side may be
    absent when the hunk only adds or only removes lines)."""
    removed: Optional[str] = None
    added: Optional[str] = None
    hunks = 0
    for line in difflib.unified_diff(expected, actual, lineterm="", n=0):
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("@@"):
            hunks += 1
            if hunks > 1:
                break
            continue
        if line.startswith("-") and removed is None:
            removed = line[1:].strip()[:120]
        elif line.startswith("+") and added is None:
            added = line[1:].strip()[:120]
    parts = []
    if removed is not None:
        parts.append(f"scaffold: {removed}")
    if added is not None:
        parts.append(f"repo: {added}")
    return "; ".join(parts)


def _changed_lines(expected: List[str], actual: List[str]) -> int:
    matcher = difflib.SequenceMatcher(a=expected, b=actual, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal")


class WorkflowContentCheck:
    name: str = NAME

    def __init__(self, renderer: Optional[Renderer] = None) -> None:
        self._renderer = renderer or render_scaffold_workflows

    def _variants(self, snapshot: RepoSnapshot) -> List[Dict[str, str]]:
        deployed = snapshot.archetype == "deployed-service"
        if snapshot.repo_type == "cursor-plugin":
            return [self._renderer("cursor-plugin", False, False), self._renderer("cursor-plugin", True, False)]
        return [self._renderer("mcp-server", False, deployed)]

    def run(self, snapshot: RepoSnapshot) -> Iterable[Finding]:
        if NAME in snapshot.config.skip_checks or snapshot.repo_type == "unknown":
            return ()
        try:
            variants = self._variants(snapshot)
        except ImportError as exc:
            return [Finding(
                repo=snapshot.slug, file=None, check=NAME, severity="info",
                message=f"skipped: cannot render the scaffold ({exc}); install Jinja2",
            )]
        except _scaffold_errors() as exc:
            return [Finding(
                repo=snapshot.slug, file=None, check=NAME, severity="info",
                message=f"skipped: cannot render the scaffold ({exc})",
            )]

        out: List[Finding] = []
        for wf_name in sorted({n for v in variants for n in v}):
            actual_text = snapshot.workflow_texts.get(wf_name)
            if actual_text is None:
                continue  # absence belongs to required-workflows
            actual = normalize(actual_text)
            best: Optional[Tuple[int, str]] = None
            for variant in variants:
                if wf_name not in variant:
                    continue
                expected = normalize(variant[wf_name])
                changed = _changed_lines(expected, actual)
                if best is None or changed < best[0]:
                    best = (changed, _first_difference(expected, actual))
            if best is None or best[0] == 0:
                continue
            out.append(Finding(
                repo=snapshot.slug,
                file=Path(".github/workflows") / wf_name,
                check=NAME,
                severity="info",
                message=(
                    f"differs from the current scaffold ({best[0]} line(s), pins and "
                    f"comments ignored); first difference - {best[1]}"
                ),
                suggested_fix=(
                    "re-render the workflow with scaffold/create-tool.py --no-register "
                    "and port the scaffold changes, keeping deliberate local edits"
                ),
            ))
        return out
