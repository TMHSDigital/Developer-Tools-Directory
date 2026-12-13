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
* A workflow that carries a full-line ``# drift-ignore: workflow-content``
  comment is not compared (an ``info`` finding with code
  ``pragma-skipped`` says so). ``--fix-workflows`` leaves it alone too.

``--fix-workflows`` (local only, ``scripts/drift_check/fix_workflows.py``)
writes these renders into the repo, carrying the repo's own pins over with
``carry_pins``.
"""
from __future__ import annotations

import difflib
import re
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from ..models import Finding, Pragma, RepoSnapshot
from ..pragma import _parse_html_pragma_body


NAME = "workflow-content"
META_ROOT = Path(__file__).resolve().parents[3]

# (repo_type, has_mcp, deployed_service) -> {workflow filename: text}
Renderer = Callable[[str, bool, bool], Dict[str, str]]

# Version pins, matched as ``key`` + ``sep`` + ``pin``. ``normalize``
# replaces the pin with ``vN``; ``carry_pins`` replaces it with the repo's
# own value for the same key. One list, so both agree on what a pin is.
_PIN_PATTERNS: Tuple[re.Pattern, ...] = (
    re.compile(r"(?P<key>uses:\s*actions/[\w.-]+)(?P<sep>@)(?P<pin>v\d+(?:\.\d+)*)"),
    re.compile(r"(?P<key>/\.github/actions/[\w.-]+)(?P<sep>@)(?P<pin>v\d+(?:\.\d+)*)"),
    re.compile(r"(?P<key>(?:meta-repo-ref|ref):)(?P<sep>\s*)(?P<pin>v\d+(?:\.\d+)*)(?=\s*$)"),
)

_WORKFLOW_PRAGMA_RE = re.compile(r"^\s*#\s*drift-ignore\s*:\s*(?P<body>.+?)\s*$")


def _pin_key(match: "re.Match[str]") -> str:
    return re.sub(r"\s+", " ", match.group("key"))


def _lines(text: str) -> List[str]:
    return text.replace("\r\n", "\n").split("\n")


def normalize(text: str) -> List[str]:
    """Lines that matter for a structural comparison."""
    out: List[str] = []
    for raw in _lines(text):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for pattern in _PIN_PATTERNS:
            line = pattern.sub(lambda m: m.group("key") + m.group("sep") + "vN", line)
        out.append(line)
    return out


def _import_generator():
    """``scaffold.generator``, the one module name every caller uses (#316),
    so there is a single ``ScaffoldError`` class. Needs Jinja2."""
    if str(META_ROOT) not in sys.path:
        sys.path.insert(0, str(META_ROOT))
    from scaffold import generator  # type: ignore

    return generator


def collect_pins(text: str) -> Dict[str, List[str]]:
    """Pin values per key (``uses: actions/checkout``, a meta composite
    action path, ``meta-repo-ref:``, ``ref:``), in file order. Full-line
    comments are ignored."""
    pins: Dict[str, List[str]] = {}
    for line in _lines(text):
        if line.strip().startswith("#"):
            continue
        for pattern in _PIN_PATTERNS:
            for m in pattern.finditer(line.rstrip()):
                pins.setdefault(_pin_key(m), []).append(m.group("pin"))
    return pins


def carry_pins(rendered: str, existing: str) -> Tuple[str, int]:
    """*rendered* with each pin replaced by *existing*'s pin for the same
    key, so a rewrite keeps the repo's Dependabot bumps and meta-repo ref.

    The n-th occurrence of a key takes the repo's n-th value (its last one
    when the render has more). Keys the repo does not have keep the
    scaffold's pin. Returns the text and the number of pins that changed.
    """
    pins = collect_pins(existing)
    seen: Dict[str, int] = {}
    changed = 0

    def repl(m: "re.Match[str]") -> str:
        nonlocal changed
        key = _pin_key(m)
        values = pins.get(key)
        if not values:
            return m.group(0)
        idx = seen.get(key, 0)
        seen[key] = idx + 1
        value = values[min(idx, len(values) - 1)]
        if value != m.group("pin"):
            changed += 1
        return m.group("key") + m.group("sep") + value

    out: List[str] = []
    for line in rendered.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        eol = line[len(body):]
        if not body.strip().startswith("#"):
            for pattern in _PIN_PATTERNS:
                body = pattern.sub(repl, body)
        out.append(body + eol)
    return "".join(out), changed


def workflow_pragma(text: str) -> Optional[Pragma]:
    """The ``# drift-ignore: workflow-content`` pragma of a workflow file,
    if any. Same body shapes as the prose-file HTML pragma: a bare name, a
    comma or bracket list, and an optional ``reason="..."``."""
    for idx, raw in enumerate(_lines(text), start=1):
        m = _WORKFLOW_PRAGMA_RE.match(raw)
        if not m:
            continue
        for p in _parse_html_pragma_body(m.group("body"), idx):
            if p.check_name == NAME:
                return p
    return None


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


def closest_render(
    variants: List[Dict[str, str]], wf_name: str, actual_text: str
) -> Optional[Tuple[int, str, str]]:
    """``(changed lines, first difference, rendered text)`` for the variant
    closest to *actual_text*, or None when no variant renders *wf_name*."""
    actual = normalize(actual_text)
    best: Optional[Tuple[int, str, str]] = None
    for variant in variants:
        if wf_name not in variant:
            continue
        expected = normalize(variant[wf_name])
        changed = _changed_lines(expected, actual)
        if best is None or changed < best[0]:
            best = (changed, _first_difference(expected, actual), variant[wf_name])
    return best


def scaffold_variants(renderer: Renderer, snapshot: RepoSnapshot) -> List[Dict[str, str]]:
    """Every scaffold render the repo could be compared with."""
    deployed = snapshot.archetype == "deployed-service"
    if snapshot.repo_type == "cursor-plugin":
        return [renderer("cursor-plugin", False, False), renderer("cursor-plugin", True, False)]
    return [renderer("mcp-server", False, deployed)]


class WorkflowContentCheck:
    name: str = NAME

    def __init__(self, renderer: Optional[Renderer] = None) -> None:
        self._renderer = renderer or render_scaffold_workflows

    def _variants(self, snapshot: RepoSnapshot) -> List[Dict[str, str]]:
        return scaffold_variants(self._renderer, snapshot)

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
            pragma = workflow_pragma(actual_text)
            if pragma is not None:
                out.append(Finding(
                    repo=snapshot.slug,
                    file=Path(".github/workflows") / wf_name,
                    check=NAME,
                    severity="info",
                    message=(
                        "skipped by drift-ignore pragma"
                        + (f" (reason: {pragma.reason})" if pragma.reason else "")
                    ),
                    code="pragma-skipped",
                ))
                continue
            best = closest_render(variants, wf_name, actual_text)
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
                    "run drift_check --local <repo> --fix-workflows to write the "
                    "scaffold render with this repo's pins, then review the diff "
                    "and restore deliberate local edits"
                ),
            ))
        return out
