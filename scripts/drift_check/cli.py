"""CLI entrypoint. Implements the exit-code contract from the Phase 2
acceptance criteria:

    0 - no finding at or above --fail-on (default warn); lower-severity
        findings may still be reported
    1 - at least one finding at or above --fail-on (an error, or a warning
        with the default --fail-on warn)
    2 - tool error (config, registry or STANDARDS_VERSION malformed, repo
        path missing, every remote snapshot failed, a sticky-issue failure
        without --sticky-best-effort, or an unexpected exception)

Invocation, from the repo root (the composite action uses this form)::

    python -m scripts.drift_check.cli --local /path/to/CFX-Developer-Tools
    python -m scripts.drift_check.cli --local <path> --format json
    python -m scripts.drift_check.cli --local <path> --fix

``python scripts/drift_check/cli.py ...`` still works for older docs and
local habits; see the sys.path note below.

``--fix`` delegates to the stamper scripts that ship in this repo under
``scripts/`` (``add_frontmatter.py``, ``add_comment_marker.py``); pass
``--fix-scripts`` to use another copy. No git operations, no PRs.

``--fix-workflows`` writes the scaffold render of missing required
workflows and of workflows that differ from the scaffold, keeping each
repo's version pins (``fix_workflows.py``). Local clones only: it refuses
``--remote`` and ``--all``, and the composite action never passes it.
"""
from __future__ import annotations

import sys as _sys
# When invoked as `python scripts/drift_check/cli.py`, Python prepends the
# script's own directory to sys.path[0], where a module named like a stdlib
# one would shadow it (the package's former `types.py` did, before it became
# `models.py`, #192). Scrub it before any further imports run.
if _sys.path and _sys.path[0].rstrip("/\\").endswith("drift_check"):
    _sys.path.pop(0)

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence

# One import block for both `python -m scripts.drift_check.cli` and
# `python scripts/drift_check/cli.py`: the script form puts the repo root on
# sys.path so the absolute imports below resolve the same way.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.drift_check.checks import (  # noqa: E402
    BrokenRefsCheck,
    PlaceholdersCheck,
    RequiredRefsCheck,
    RequiredWorkflowsCheck,
    StaleCountsCheck,
    VersionSignalCheck,
    WorkflowContentCheck,
)
from scripts.drift_check.checks.required_refs import RequiredRefsError, load_required_refs  # noqa: E402
from scripts.drift_check.checks.workflow_content import _scaffold_errors  # noqa: E402
from scripts.drift_check.config import ConfigError, load_config  # noqa: E402
from scripts.drift_check.fix_workflows import fix_workflows  # noqa: E402
from scripts.drift_check.models import Finding, RepoSnapshot, Version  # noqa: E402
from scripts.drift_check.report import annotations, gh_summary, issue, json_out, markdown  # noqa: E402
from scripts.drift_check.semver import parse_version  # noqa: E402
from scripts.drift_check.signals import _classify_by_name  # noqa: E402
from scripts.drift_check.snapshot import (  # noqa: E402
    RemoteSnapshotError,
    build_local_snapshot,
    build_remote_snapshot,
    list_meta_standards,
)
from scripts.validate_registry import FLEET_LIVE_STATUSES  # noqa: E402


# The stamper scripts ship in this repo: scripts/add_frontmatter.py and
# scripts/add_comment_marker.py, one level above this package.
DEFAULT_PHASE1_SCRIPTS = Path(__file__).resolve().parents[1]

# Wall-clock budget for all remote snapshots of one run (#307). Each git call
# is capped at GIT_TIMEOUT_SECONDS, but a slow fleet can still add up to the
# workflow's 15-minute job timeout, which kills the job before any report is
# written. Past this deadline the remaining repos are recorded as failures
# and the report is still written. 0 or less disables the deadline.
SNAPSHOT_DEADLINE_SECONDS = 540


def _find_repo_root() -> Path:
    """Walk up from this file to the repo that contains ``STANDARDS_VERSION``."""
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "STANDARDS_VERSION").is_file():
            return candidate
    return here.parents[2]


def _read_meta_version(repo_root: Path) -> Version:
    raw = (repo_root / "STANDARDS_VERSION").read_text(encoding="utf-8").strip()
    v = parse_version(raw)
    if v is None:
        # A tool error (exit 2), not drift: a string SystemExit would exit 1
        # and read as "drift detected" with zero findings (#300).
        print(
            f"error: meta-repo STANDARDS_VERSION is not a valid semver: {raw!r}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return v


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="drift_check",
        description="Check tool repos for drift from the meta-repo standards (version signals, references, required workflows, stale counts).",
    )
    p.add_argument(
        "--local",
        action="append",
        default=[],
        metavar="PATH",
        help="path to a local clone to check (repeatable)",
    )
    p.add_argument(
        "--remote",
        action="append",
        default=[],
        metavar="OWNER/REPO",
        help=(
            "GitHub repo to sparse-checkout and check (repeatable). "
            "Requires --gh-token. Use bare slug for default org "
            "TMHSDigital."
        ),
    )
    p.add_argument(
        "--all",
        action="store_true",
        help=(
            "check every live repo in registry.json (every status except "
            "deprecated and archived) via sparse-checkout. "
            "Requires --gh-token."
        ),
    )
    p.add_argument(
        "--gh-token",
        default=None,
        help=(
            "GitHub token for --remote / --all. Falls back to "
            "$DRIFT_CHECK_TOKEN, then $GITHUB_TOKEN."
        ),
    )
    p.add_argument(
        "--update-sticky-issue",
        action="store_true",
        help=(
            "after running checks, upsert the sticky drift-report issue "
            "on the meta-repo. Requires an issues token: --issues-token, "
            "$DRIFT_CHECK_ISSUES_TOKEN, or the --gh-token resolution."
        ),
    )
    p.add_argument(
        "--issues-token",
        default=None,
        help=(
            "token for the sticky-issue writes when it differs from the "
            "clone token (e.g. the workflow GITHUB_TOKEN with issues:write). "
            "Falls back to $DRIFT_CHECK_ISSUES_TOKEN, then the --gh-token "
            "resolution."
        ),
    )
    p.add_argument(
        "--sticky-issue-repo",
        default="TMHSDigital/Developer-Tools-Directory",
        help="repo to host the sticky issue (default: meta-repo)",
    )
    p.add_argument(
        "--format",
        choices=("markdown", "json", "gh-summary"),
        default="markdown",
        help="output format (default: markdown)",
    )
    p.add_argument(
        "--output",
        default="-",
        help="output path, or '-' for stdout (default: -)",
    )
    p.add_argument(
        "--workflow-content",
        action="store_true",
        help=(
            "also compare workflow files with what the scaffold renders today "
            "(opt-in, info findings only; pair with --verbose to see them)"
        ),
    )
    p.add_argument(
        "--placeholders",
        action="store_true",
        help=(
            "also flag scaffold TODO placeholders left in skills, rules, "
            "AGENTS.md and CLAUDE.md (opt-in: a fresh scaffold has them by "
            "design; a placeholder description is a warning)"
        ),
    )
    p.add_argument(
        "--json-output",
        default=None,
        help=(
            "also write the JSON report to this path, from the same run as "
            "--format (one clone pass for both)"
        ),
    )
    p.add_argument(
        "--fail-on",
        choices=("error", "warn"),
        default="warn",
        help=(
            "lowest severity that makes the exit code 1 (default: warn). "
            "Use 'error' when warnings are for review only: stale-counts "
            "deliberately over-warns (#188)"
        ),
    )
    p.add_argument(
        "--sticky-best-effort",
        action="store_true",
        help=(
            "with --update-sticky-issue: report an upsert failure as a warning "
            "instead of exiting 2 (the drift exit code still applies)"
        ),
    )
    p.add_argument(
        "--gh-annotations",
        action="store_true",
        help=(
            "also print a GitHub Actions ::error / ::warning workflow command "
            "per error and warning finding, so they show on the files of the "
            "run (a file= location is given for --local repos inside "
            "$GITHUB_WORKSPACE)"
        ),
    )
    p.add_argument(
        "--snapshot-deadline",
        type=float,
        default=SNAPSHOT_DEADLINE_SECONDS,
        metavar="SECONDS",
        help=(
            "wall-clock budget for all remote snapshots; repos not started "
            "by then are reported as failures so the report is still written "
            f"(default: {SNAPSHOT_DEADLINE_SECONDS}; 0 disables)"
        ),
    )
    p.add_argument(
        "--verbose",
        action="store_true",
        help="include info-level findings in the report",
    )
    p.add_argument(
        "--fix",
        action="store_true",
        help="attempt in-place repair using Phase 1 scripts (local only)",
    )
    p.add_argument(
        "--fix-workflows",
        action="store_true",
        help=(
            "write the scaffold render of missing required workflows and of "
            "workflows that differ from the scaffold, keeping each repo's "
            "uses: pins and meta-repo-ref values (--local only; prints what "
            "it wrote; never commits: review the diff and commit yourself)"
        ),
    )
    p.add_argument(
        "--fix-scripts",
        type=Path,
        default=DEFAULT_PHASE1_SCRIPTS,
        help="directory containing add_frontmatter.py / add_comment_marker.py",
    )
    p.add_argument(
        "--config",
        type=Path,
        default=None,
        help="path to drift-checker.config.json (defaults to standards/drift-checker.config.json)",
    )
    p.add_argument(
        "--required-refs",
        type=Path,
        default=None,
        help="path to required-refs.json (defaults to standards/required-refs.json)",
    )
    p.add_argument(
        "--meta-repo",
        type=Path,
        default=None,
        help=(
            "path to the meta-repo root for resolving standards/*.md references "
            "(defaults to the repo that contains STANDARDS_VERSION)"
        ),
    )
    p.add_argument(
        "--meta-commit",
        default="HEAD",
        help="meta-repo commit SHA for the snapshot record (default: HEAD)",
    )
    return p


def _build_snapshots(
    local_paths: Sequence[Path],
    remote_slugs: Sequence[str],
    meta_version: Version,
    meta_commit: str,
    config_path: Optional[Path],
    meta_repo_path: Path,
    required_refs_path: Optional[Path],
    gh_token: Optional[str],
    failures: Optional[List[Finding]] = None,
    deadline_seconds: Optional[float] = None,
) -> List[RepoSnapshot]:
    """Build every snapshot. A remote repo that cannot be snapshotted is not
    a reason to drop the whole fleet report (#162): when *failures* is a
    list, the repo is kept as an empty placeholder snapshot and an error
    Finding is appended to *failures*; otherwise it is a tool error (exit 2).

    With a positive *deadline_seconds*, remote repos not started within that
    many seconds of the first one are recorded as failures without being
    cloned, so one stalled repo cannot cost the whole report (#307).
    """
    if config_path is None:
        config_path = meta_repo_path / "standards" / "drift-checker.config.json"
        if not config_path.is_file():
            print(
                f"warning: config not found at {config_path}; using permissive defaults",
                file=sys.stderr,
            )

    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)

    try:
        required_refs = load_required_refs(
            required_refs_path
            if required_refs_path is not None
            else meta_repo_path / "standards" / "required-refs.json"
        )
    except RequiredRefsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)

    meta_standards = list_meta_standards(meta_repo_path)

    snapshots: List[RepoSnapshot] = []
    for path in local_paths:
        if not path.is_dir():
            print(f"error: --local path is not a directory: {path}", file=sys.stderr)
            raise SystemExit(2)
        snapshots.append(
            build_local_snapshot(
                repo_path=path,
                meta_version=meta_version,
                meta_commit=meta_commit,
                config=cfg,
                meta_standards=meta_standards,
                meta_required_refs=dict(required_refs),
            )
        )

    if remote_slugs:
        if not gh_token:
            # Every registry repo is public; a token only adds private-repo
            # access and a higher rate limit (#260).
            print(
                "warning: no --gh-token (or $DRIFT_CHECK_TOKEN / $GITHUB_TOKEN); "
                "cloning without credentials, so private repos will fail",
                file=sys.stderr,
            )
            gh_token = ""
        started = time.monotonic()
        for slug in remote_slugs:
            owner, _, name = slug.partition("/")
            if not name:
                owner, name = "TMHSDigital", owner
            if deadline_seconds and deadline_seconds > 0 and (
                time.monotonic() - started >= deadline_seconds
            ):
                reason = (
                    f"not checked: the {deadline_seconds:g}s snapshot deadline "
                    "passed before this repo was reached"
                )
                print(f"error: {owner}/{name}: {reason}", file=sys.stderr)
                if failures is None:
                    raise SystemExit(2)
                snapshots.append(_placeholder_snapshot(
                    name, meta_version, meta_commit, cfg, meta_standards, required_refs,
                ))
                failures.append(Finding(
                    repo=name,
                    file=None,
                    check="snapshot",
                    severity="error",
                    message=f"{owner}/{name} {reason}",
                    suggested_fix="re-run the drift check; if it recurs, look for a slow or stalled clone",
                    code="snapshot-deadline",
                ))
                continue
            try:
                snapshots.append(
                    build_remote_snapshot(
                        repo_slug=name,
                        meta_version=meta_version,
                        meta_commit=meta_commit,
                        config=cfg,
                        gh_token=gh_token,
                        owner=owner,
                        meta_standards=meta_standards,
                        meta_required_refs=dict(required_refs),
                    )
                )
            except RemoteSnapshotError as exc:
                print(
                    f"error: remote snapshot failed for {owner}/{name}: {exc}",
                    file=sys.stderr,
                )
                if failures is None:
                    raise SystemExit(2)
                snapshots.append(_placeholder_snapshot(
                    name, meta_version, meta_commit, cfg, meta_standards, required_refs,
                ))
                failures.append(
                    Finding(
                        repo=name,
                        file=None,
                        check="snapshot",
                        severity="error",
                        message=f"remote snapshot failed for {owner}/{name}: {exc}",
                        suggested_fix="check the repo name, visibility and the token's access",
                        code="snapshot-failed",
                    )
                )
    return snapshots


def _placeholder_snapshot(
    name, meta_version, meta_commit, cfg, meta_standards, required_refs
) -> RepoSnapshot:
    """An empty snapshot that keeps a repo that could not be cloned in the
    report, so its failure Finding has a row to attach to."""
    return RepoSnapshot(
        slug=name,
        repo_type="unknown",
        files={},
        meta_version=meta_version,
        meta_commit=meta_commit,
        config=cfg.resolve(name, "unknown"),
        meta_standards=meta_standards,
        meta_required_refs=dict(required_refs),
    )


def _resolve_gh_token(args_token: Optional[str]) -> Optional[str]:
    """Token precedence: explicit flag > $DRIFT_CHECK_TOKEN > $GITHUB_TOKEN."""
    import os
    if args_token:
        return args_token
    return os.environ.get("DRIFT_CHECK_TOKEN") or os.environ.get("GITHUB_TOKEN")


def _expand_all_repos(meta_repo_path: Path) -> List[str]:
    """Read registry.json from the meta-repo and return every live repo
    slug (owner/name): all statuses except ``deprecated`` and ``archived``.
    Experimental and beta repos are included because new tools are the
    ones most likely to drift."""
    import json
    reg_path = meta_repo_path / "registry.json"
    if not reg_path.is_file():
        print(
            f"error: --all requires registry.json at {reg_path}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
        return [r["repo"] for r in data if r.get("status") in FLEET_LIVE_STATUSES]
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        # A malformed registry is a tool error (exit 2), not drift (#300).
        print(f"error: cannot read the repo list from {reg_path}: {exc!r}", file=sys.stderr)
        raise SystemExit(2)


def _run_checks(
    snapshots: Sequence[RepoSnapshot],
    *,
    workflow_content: bool = False,
    placeholders: bool = False,
) -> List[Finding]:
    findings: List[Finding] = []
    checks = [
        VersionSignalCheck(),
        BrokenRefsCheck(),
        RequiredRefsCheck(),
        RequiredWorkflowsCheck(),
        StaleCountsCheck(),
    ]
    if workflow_content:
        checks.append(WorkflowContentCheck())
    if placeholders:
        checks.append(PlaceholdersCheck())
    for snap in snapshots:
        for check in checks:
            findings.extend(check.run(snap))
    return findings


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _main(args)
    except SystemExit as exc:
        # Every deliberate exit inside the run is SystemExit(<int>); anything
        # else (a message string, None) is still a tool error.
        return exc.code if isinstance(exc.code, int) else 2
    except Exception as exc:
        # The contract reserves 1 for drift: an unexpected crash must not
        # exit 1 and read as "drift detected" (#300).
        print(f"error: drift checker crashed: {exc!r}", file=sys.stderr)
        return 2


def _main(args: argparse.Namespace) -> int:
    repo_root = _find_repo_root()
    meta_repo_path = args.meta_repo.resolve() if args.meta_repo else repo_root
    gh_token = _resolve_gh_token(args.gh_token)

    if args.fix_workflows and (args.remote or args.all):
        # A remote snapshot is a throwaway sparse clone: writing into it
        # would change nothing, and --fix-workflows is a local tool (#322).
        print(
            "error: --fix-workflows works on --local clones only; "
            "it refuses --remote and --all",
            file=sys.stderr,
        )
        return 2

    remote_slugs: List[str] = list(args.remote)
    if args.all:
        remote_slugs.extend(_expand_all_repos(meta_repo_path))

    if not args.local and not remote_slugs:
        print(
            "error: at least one of --local, --remote, or --all is required",
            file=sys.stderr,
        )
        return 2

    local_paths = [Path(p).resolve() for p in args.local]

    try:
        meta_version = _read_meta_version(meta_repo_path)
    except OSError as exc:
        print(f"error: cannot read STANDARDS_VERSION: {exc}", file=sys.stderr)
        return 2

    def build(failures: List[Finding]) -> List[RepoSnapshot]:
        return _build_snapshots(
            local_paths=local_paths,
            remote_slugs=remote_slugs,
            meta_version=meta_version,
            meta_commit=args.meta_commit,
            config_path=args.config,
            meta_repo_path=meta_repo_path,
            required_refs_path=args.required_refs,
            gh_token=gh_token,
            failures=failures,
            deadline_seconds=args.snapshot_deadline,
        )

    snapshot_failures: List[Finding] = []
    snapshots = build(snapshot_failures)
    if remote_slugs and not local_paths and len(snapshot_failures) == len(remote_slugs):
        print("error: every remote snapshot failed; nothing to report", file=sys.stderr)
        # Still record why, where the run is looked at: the step summary and
        # the JSON report (#305). The sticky issue is left alone; a run that
        # checked nothing says nothing about the fleet.
        _write_failure_reports(snapshots, snapshot_failures, args)
        return 2

    findings = snapshot_failures + _run_checks(
        snapshots, workflow_content=args.workflow_content, placeholders=args.placeholders
    )

    touched = 0
    if args.fix:
        touched += _apply_fixes_live(
            snapshots=snapshots,
            local_paths=local_paths,
            findings=findings,
            scripts_dir=args.fix_scripts,
            meta_version=meta_version,
        )
    if args.fix_workflows:
        touched += _apply_workflow_fixes(snapshots, local_paths)
    if touched:
        snapshot_failures = []
        snapshots = build(snapshot_failures)
        findings = snapshot_failures + _run_checks(
            snapshots,
            workflow_content=args.workflow_content,
            placeholders=args.placeholders,
        )

    # The sticky upsert runs before the reports are written so its result
    # can go into the JSON report, which the composite action reads instead
    # of grepping stdout (#359).
    sticky: Optional[dict] = None
    sticky_rc: Optional[int] = None
    if args.update_sticky_issue:
        sticky, sticky_rc = _update_sticky_issue(snapshots, findings, args, gh_token)

    if args.format == "gh-summary":
        try:
            path = gh_summary.write_summary(snapshots, findings, verbose=args.verbose)
        except gh_summary.GHSummaryError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        err = sum(1 for f in findings if f.severity == "error")
        warn = sum(1 for f in findings if f.severity == "warn")
        sys.stdout.write(
            f"Wrote gh-summary to {path} ({err} errors, {warn} warnings)\n"
        )
    else:
        out_text = _render(snapshots, findings, args.format, args.verbose)
        if args.output == "-":
            sys.stdout.write(out_text)
        else:
            Path(args.output).write_text(out_text, encoding="utf-8", newline="\n")

    if args.json_output:
        Path(args.json_output).write_text(
            json_out.render(snapshots, findings, verbose=args.verbose, sticky=sticky),
            encoding="utf-8",
            newline="\n",
        )

    if args.gh_annotations:
        sys.stdout.write(annotations.render(
            findings,
            local_roots=_local_roots(snapshots, local_paths),
            workspace=os.environ.get("GITHUB_WORKSPACE"),
        ))

    if sticky is not None:
        sys.stdout.write(
            f"Sticky issue: {sticky['action']}"
            + (f" - {sticky['url']}" if sticky.get("url") else "")
            + "\n"
        )
    if sticky_rc is not None:
        return sticky_rc
    return _exit_code(findings, args.fail_on)


def _update_sticky_issue(
    snapshots: Sequence[RepoSnapshot],
    findings: Sequence[Finding],
    args: argparse.Namespace,
    gh_token: Optional[str],
) -> "tuple[dict, Optional[int]]":
    """Upsert the sticky issue. Returns the result for the JSON report and
    an exit code that overrides the drift one (2), or None to keep it."""
    # Only the issues token is needed here: the clone token is optional
    # because public repos clone anonymously (#339).
    issues_token = (
        args.issues_token
        or os.environ.get("DRIFT_CHECK_ISSUES_TOKEN")
        or gh_token
    )
    if not issues_token:
        print(
            "error: --update-sticky-issue requires an issues token: "
            "--issues-token, $DRIFT_CHECK_ISSUES_TOKEN, or --gh-token "
            "($DRIFT_CHECK_TOKEN / $GITHUB_TOKEN)",
            file=sys.stderr,
        )
        return {"action": "failed", "url": None, "error": "no issues token"}, 2
    try:
        action, url = issue.upsert_sticky_issue(
            snapshots,
            findings,
            meta_commit=args.meta_commit,
            repo=args.sticky_issue_repo,
            gh_token=issues_token,
        )
    except RuntimeError as exc:
        result = {"action": "failed", "url": None, "error": str(exc)}
        if not args.sticky_best_effort:
            print(f"error: sticky-issue upsert failed: {exc}", file=sys.stderr)
            return result, 2
        print(f"warning: sticky-issue upsert failed: {exc}", file=sys.stderr)
        return result, None
    return {"action": action, "url": url, "error": None}, None


def _local_roots(
    snapshots: Sequence[RepoSnapshot], local_paths: Sequence[Path]
) -> dict:
    """Map each local snapshot's slug to its checkout root. Local snapshots
    come first in *snapshots*, in --local order."""
    return {snap.slug: path for snap, path in zip(snapshots, local_paths)}


def _write_failure_reports(
    snapshots: Sequence[RepoSnapshot],
    failures: Sequence[Finding],
    args: argparse.Namespace,
) -> None:
    """Best-effort record of a run that could not check anything (#305)."""
    if args.format == "gh-summary":
        try:
            gh_summary.write_failure_summary(failures)
        except (gh_summary.GHSummaryError, OSError) as exc:
            print(f"warning: could not write the step summary: {exc}", file=sys.stderr)
    if args.json_output:
        try:
            Path(args.json_output).write_text(
                json_out.render(snapshots, failures, verbose=args.verbose),
                encoding="utf-8",
                newline="\n",
            )
        except OSError as exc:
            print(f"warning: could not write {args.json_output}: {exc}", file=sys.stderr)
    if args.gh_annotations:
        sys.stdout.write(annotations.render(failures))


def _render(
    snapshots: Sequence[RepoSnapshot],
    findings: Sequence[Finding],
    fmt: str,
    verbose: bool,
) -> str:
    if fmt == "json":
        return json_out.render(snapshots, findings, verbose=verbose)
    return markdown.render(snapshots, findings, verbose=verbose)


def _exit_code(findings: Sequence[Finding], fail_on: str = "warn") -> int:
    """1 when any finding is at or above ``fail_on``; warnings still appear
    in every report either way."""
    failing = ("error",) if fail_on == "error" else ("error", "warn")
    return 1 if any(f.severity in failing for f in findings) else 0


def _apply_fixes_live(
    snapshots: Sequence[RepoSnapshot],
    local_paths: Sequence[Path],
    findings: Sequence[Finding],
    scripts_dir: Path,
    meta_version: Version,
) -> int:
    """Run the Phase 1 scripts against each fixable Finding.

    Fixable = ``version-signal`` error findings (missing or malformed
    signal, or MAJOR.MINOR/patch drift). Pragma-skipped and tool_newer
    findings are left alone; those require human review.
    """
    fm = scripts_dir / "add_frontmatter.py"
    cm = scripts_dir / "add_comment_marker.py"
    if not fm.is_file() or not cm.is_file():
        print(
            f"error: --fix requires Phase 1 scripts in {scripts_dir}",
            file=sys.stderr,
        )
        raise SystemExit(2)

    slug_to_root: dict[str, Path] = {}
    for path, snap in zip(local_paths, snapshots):
        slug_to_root[snap.slug] = path

    touched = 0
    for f in findings:
        if f.check != "version-signal":
            continue
        if f.severity not in ("error", "warn", "info"):
            continue
        if f.file is None:
            continue
        if f.severity == "info":
            # Could be patch_differs or pragma-skip. Only patch_differs is
            # fixable; select on the stable code, never the message (#359).
            if f.code == "pragma-skipped":
                continue
        if f.severity == "warn":
            # tool_newer: a human should look. Skip.
            continue

        root = slug_to_root.get(f.repo)
        if root is None:
            continue
        abs_path = root / f.file
        fmt = _classify_by_name(f.file)
        script = fm if fmt == "yaml-frontmatter" else cm
        result = subprocess.run(
            [sys.executable, str(script), str(abs_path), str(meta_version)],
            capture_output=True,
            text=True,
            # Only stderr is read, for the warning below (#308).
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0:
            touched += 1
        else:
            print(
                f"warning: fix failed for {abs_path}: {result.stderr.strip()}",
                file=sys.stderr,
            )
    return touched


def _apply_workflow_fixes(
    snapshots: Sequence[RepoSnapshot], local_paths: Sequence[Path]
) -> int:
    """Run ``--fix-workflows`` on the local snapshots (the first
    ``len(local_paths)``; remote runs are refused earlier) and print one
    summary line per file to stderr, so a stdout report stays parseable.
    Returns the number of files written. A scaffold that cannot be
    rendered is a tool error (exit 2)."""
    try:
        fixes = fix_workflows(snapshots[: len(local_paths)], local_paths)
    except (ImportError, *_scaffold_errors()) as exc:
        print(f"error: --fix-workflows cannot render the scaffold: {exc}", file=sys.stderr)
        raise SystemExit(2)
    for fix in fixes:
        print(f"fix-workflows: {fix.describe()}", file=sys.stderr)
    written = sum(1 for f in fixes if f.action in ("created", "rewritten"))
    print(
        f"fix-workflows: {written} file(s) written; nothing was committed, "
        "review the diff and commit it yourself",
        file=sys.stderr,
    )
    return written


if __name__ == "__main__":
    sys.exit(main())
