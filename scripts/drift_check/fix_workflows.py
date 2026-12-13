"""``--fix-workflows``: write the scaffold's workflows into local clones (#322).

The workflow-content check (``checks/workflow_content.py``) says which
workflows differ from what the scaffold renders today; this module writes
that render into the repo, so a scaffold hardening reaches the fleet without
hand-porting it into every repo.

What it writes, per local repo:

* a required workflow that is absent (the ``required-workflows`` set for the
  repo's type, without ``publish.yml`` for a deployed-service): the scaffold
  render, as is;
* a workflow the workflow-content check reports as different: the closest
  scaffold render, with the repo's own version pins carried over
  (``uses: actions/x@vN``, the meta composite actions' ``@vX.Y``, and
  ``meta-repo-ref`` / ``ref`` values: the pins the check ignores).

What it leaves alone:

* every repo with ``workflow-content`` in its ``skip_checks``;
* missing workflows of a repo with ``required-workflows`` in its
  ``skip_checks``;
* a workflow with a ``# drift-ignore: workflow-content`` comment;
* repos of unknown type.

It only writes files. It never runs git, never commits and never opens a
PR: the caller reviews the diff, restores any deliberate local edit (a
rewrite drops the repo's own comments and changes), and commits. The CLI
only allows it with ``--local`` repos; it is never on in the composite action.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Set

from .checks.required_workflows import DEPLOYED_SERVICE, PUBLISH_WORKFLOW
from .checks.required_workflows import NAME as REQUIRED_WORKFLOWS
from .checks.workflow_content import NAME as WORKFLOW_CONTENT
from .checks.workflow_content import (
    Renderer,
    WorkflowContentCheck,
    carry_pins,
    closest_render,
    render_scaffold_workflows,
    scaffold_variants,
)
from .models import RepoSnapshot

WORKFLOWS_DIR = Path(".github") / "workflows"


@dataclass(frozen=True)
class WorkflowFix:
    """One line of the per-file summary."""

    repo: str
    file: Optional[Path]
    action: str  # "created", "rewritten" or "skipped"
    detail: str

    def describe(self) -> str:
        where = f"{self.repo}: {self.file.as_posix()}" if self.file else self.repo
        return f"{self.action} {where} ({self.detail})"


def _missing_required(snapshot: RepoSnapshot) -> List[str]:
    """Required workflows absent from the repo, as the required-workflows
    check computes them."""
    required: Set[str] = set(snapshot.config.required_workflows)
    if snapshot.repo_type == "mcp-server" and snapshot.archetype == DEPLOYED_SERVICE:
        required.discard(PUBLISH_WORKFLOW)
    return sorted(required - set(snapshot.present_workflows))


def _write(path: Path, text: str, like: Optional[str]) -> None:
    """Write *text*, keeping CRLF line endings when the file it replaces
    used them."""
    if like is not None and "\r\n" in like:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def fix_repo_workflows(
    snapshot: RepoSnapshot,
    root: Path,
    renderer: Optional[Renderer] = None,
) -> List[WorkflowFix]:
    """Write the scaffold workflows into the clone at *root*. Raises
    ``ImportError`` (no Jinja2) or the generator's ``ScaffoldError`` when
    the scaffold cannot be rendered; the caller treats that as a tool
    error."""
    renderer = renderer or render_scaffold_workflows
    slug = snapshot.slug
    if snapshot.repo_type == "unknown":
        return [WorkflowFix(slug, None, "skipped", "unknown repo type")]
    if WORKFLOW_CONTENT in snapshot.config.skip_checks:
        return [WorkflowFix(slug, None, "skipped", f"{WORKFLOW_CONTENT} is in skip_checks")]

    fixes: List[WorkflowFix] = []
    variants = scaffold_variants(renderer, snapshot)

    if REQUIRED_WORKFLOWS not in snapshot.config.skip_checks:
        if snapshot.repo_type == "cursor-plugin":
            # The optional Python MCP server changes validate.yml and
            # label-sync.yml; on disk, unlike in a snapshot, it can be seen.
            variant = variants[1] if (root / "mcp-server").is_dir() else variants[0]
        else:
            variant = variants[0]
        for wf_name in _missing_required(snapshot):
            rel = WORKFLOWS_DIR / wf_name
            if wf_name not in variant:
                fixes.append(WorkflowFix(slug, rel, "skipped", "required but the scaffold does not render it"))
                continue
            _write(root / rel, variant[wf_name], like=None)
            fixes.append(WorkflowFix(slug, rel, "created", "missing required workflow"))

    stale = [
        f for f in WorkflowContentCheck(renderer).run(snapshot)
        if f.file is not None
    ]
    for finding in stale:
        rel = finding.file
        if finding.code == "pragma-skipped":
            fixes.append(WorkflowFix(slug, rel, "skipped", "drift-ignore pragma"))
            continue
        existing = snapshot.workflow_texts.get(rel.name)
        if existing is None:
            continue
        best = closest_render(variants, rel.name, existing)
        if best is None:
            continue
        text, carried = carry_pins(best[2], existing)
        _write(root / rel, text, like=existing)
        fixes.append(WorkflowFix(
            slug, rel, "rewritten",
            f"{best[0]} line(s) differed; {carried} pin(s) carried over from the repo",
        ))
    return fixes


def fix_workflows(
    snapshots: Sequence[RepoSnapshot],
    roots: Sequence[Path],
    renderer: Optional[Renderer] = None,
) -> List[WorkflowFix]:
    """``fix_repo_workflows`` for each local snapshot and its root."""
    out: List[WorkflowFix] = []
    for snapshot, root in zip(snapshots, roots):
        out.extend(fix_repo_workflows(snapshot, root, renderer))
    return out
