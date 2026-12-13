"""#151 and #197: only full, non-PR meta runs write the sticky issue; the
dispatch `repos` input limits the run to those repos.

The composite action's real run: scripts are executed with a stub cli.py that
records its arguments, so these tests cover the shell logic, not just shape.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")

ACTION = REPO_ROOT / ".github" / "actions" / "drift-check" / "action.yml"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "drift-check.yml"

# The stub reports the sticky result only in the JSON report, as the real
# CLI does since #359; the action must not need a stdout line for it.
STUB = """import json, os, sys
from pathlib import Path
with open(Path(__file__).with_name("argv.log"), "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
report = {"summary": {"errors": 0, "warnings": 0}}
if "--update-sticky-issue" in sys.argv:
    report["sticky_issue"] = {
        "action": os.environ.get("STUB_STICKY", "updated"),
        "url": None,
        "error": os.environ.get("STUB_STICKY_ERROR"),
    }
if "--json-output" in sys.argv:
    out = sys.argv[sys.argv.index("--json-output") + 1]
    Path(out).write_text(json.dumps(report), encoding="utf-8")
sys.stderr.write(os.environ.get("STUB_STDERR", ""))
sys.exit(int(os.environ.get("STUB_RC", "0")))
"""


def _steps():
    return {s.get("id"): s for s in yaml.safe_load(ACTION.read_text(encoding="utf-8"))["runs"]["steps"]}


def _run_step(step_id: str, tmp_path, **env):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    tmp_path.mkdir(parents=True, exist_ok=True)
    work = tmp_path / "checker"
    (work / "scripts" / "drift_check").mkdir(parents=True)
    (work / "scripts" / "drift_check" / "cli.py").write_text(STUB, encoding="utf-8")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python").write_text(f'#!/usr/bin/env bash\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    os.chmod(shim / "python", 0o755)
    out = tmp_path / "gh_output"
    out.write_text("", encoding="utf-8")
    script = _steps()[step_id]["run"]
    full_env = {
        **os.environ,
        # After os.environ: on a GitHub runner RUNNER_TEMP is already set.
        "RUNNER_TEMP": str(tmp_path),
        "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(out),
        "GITHUB_WORKSPACE": str(tmp_path),
        "INPUT_MODE": "all",
        "INPUT_CALLER_PATH": ".",
        "INPUT_FORMAT": "json",
        "INPUT_REPOS": "",
        "META_SHA": "abc",
        "DRIFT_CHECK_ISSUES_TOKEN": "x",
        "INPUT_UPDATE_STICKY": "true",
        **env,
    }
    proc = subprocess.run([bash, "-c", script], cwd=work, env=full_env, capture_output=True, text=True)
    log = work / "scripts" / "drift_check" / "argv.log"
    calls = [line for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return proc, calls, out.read_text(encoding="utf-8")


def test_repos_input_maps_to_remote_flags(tmp_path):
    proc, calls, _ = _run_step("run", tmp_path, INPUT_REPOS="TMHSDigital/CFX-Developer-Tools, bounty-radar-mcp")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert calls, "cli was not called"
    first = calls[0]
    assert '"--all"' not in first
    assert '"--remote", "TMHSDigital/CFX-Developer-Tools"' in first
    assert '"--remote", "bounty-radar-mcp"' in first


def test_empty_repos_runs_the_whole_fleet(tmp_path):
    proc, calls, _ = _run_step("run", tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert '"--all"' in calls[0] and '"--remote"' not in calls[0]


@pytest.mark.parametrize("bad", ["a b; rm -rf /", "../x", "x/y/z", " , "])
def test_bad_repos_input_is_a_tool_error(tmp_path, bad):
    proc, calls, _ = _run_step("run", tmp_path, INPUT_REPOS=bad)
    assert proc.returncode == 2
    assert calls == []


def test_partial_run_never_writes_the_sticky_issue(tmp_path):
    proc, calls, _ = _run_step("run", tmp_path, INPUT_REPOS="bounty-radar-mcp")
    assert proc.returncode == 0
    assert len(calls) == 1 and '"--update-sticky-issue"' not in calls[0]
    assert (tmp_path / "drift-sticky-action.txt").read_text(encoding="utf-8").strip() == "skipped"


def test_full_run_writes_the_sticky_issue_in_the_same_single_pass(tmp_path):
    """#162: one CLI invocation (one clone pass) produces the report, the
    JSON counts and the sticky upsert."""
    proc, calls, out = _run_step("run", tmp_path, INPUT_FORMAT="gh-summary")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(calls) == 1, calls
    call = calls[0]
    for flag in ('"--all"', '"--update-sticky-issue"', '"--sticky-best-effort"', '"--json-output"', '"gh-summary"'):
        assert flag in call, flag
    assert "exit-code=0" in out and "error-count=0" in out
    assert (tmp_path / "drift-sticky-action.txt").read_text(encoding="utf-8").strip() == "updated"


def test_sticky_not_requested_or_no_token(tmp_path):
    proc, calls, _ = _run_step("run", tmp_path / "a", INPUT_UPDATE_STICKY="false")
    assert '"--update-sticky-issue"' not in calls[0]
    proc, calls, _ = _run_step("run", tmp_path / "b", DRIFT_CHECK_ISSUES_TOKEN="")
    assert '"--update-sticky-issue"' not in calls[0]
    assert (tmp_path / "b" / "drift-sticky-action.txt").read_text(encoding="utf-8").strip() == "skipped"


def test_sticky_step_only_publishes_the_recorded_result(tmp_path):
    (tmp_path / "drift-sticky-action.txt").write_text("reopened\n", encoding="utf-8")
    proc, calls, out = _run_step("sticky", tmp_path)
    assert proc.returncode == 0
    assert calls == [], "the sticky step must not run the checker again"
    assert "action=reopened" in out


def test_workflow_never_writes_sticky_from_pull_requests():
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["check"]["steps"] if s.get("id") == "drift")
    flag = step["with"]["update-sticky-issue"]
    assert "github.event_name != 'pull_request'" in flag
    assert "inputs.repos == ''" in flag
    assert step["with"]["repos"] == "${{ inputs.repos }}"
    group = wf["concurrency"]["group"]
    assert "'drift-check-sticky'" in group, "writing runs must share one concurrency group"
    assert wf["concurrency"]["cancel-in-progress"] is False


# ---------------- drift-check audit fixes (#305, #325, #351, #356, #359, #363) --------


def test_failed_best_effort_upsert_is_a_warning_annotation(tmp_path):
    """#305 and #359: the sticky result is read from the JSON report, and a
    failed best-effort upsert surfaces as a ::warning:: on a green run."""
    proc, _calls, _out = _run_step(
        "run", tmp_path, STUB_STICKY="failed", STUB_STICKY_ERROR="gh: HTTP 502",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (tmp_path / "drift-sticky-action.txt").read_text(encoding="utf-8").strip() == "failed"
    assert "::warning title=drift-check sticky issue::sticky-issue upsert failed: gh: HTTP 502" in proc.stdout


def test_tool_error_annotation_names_the_cause(tmp_path):
    """#305: the final ::error:: carries the checker's first error: line."""
    proc, _calls, out = _run_step(
        "run", tmp_path, STUB_RC="2",
        STUB_STDERR="warning: noise\nerror: every remote snapshot failed; nothing to report\nerror: later\n",
    )
    assert proc.returncode == 2
    assert "exit-code=2" in out
    bash = shutil.which("bash")
    env = {**os.environ, "RUNNER_TEMP": str(tmp_path), "RC": "2"}
    prop = subprocess.run([bash, "-c", _propagate_script()], env=env, capture_output=True, text=True)
    assert prop.returncode == 2
    assert "::error::tool error in drift checker: error: every remote snapshot failed; nothing to report" in prop.stdout
    assert "later" not in prop.stdout


def _propagate_script() -> str:
    steps = yaml.safe_load(ACTION.read_text(encoding="utf-8"))["runs"]["steps"]
    return next(s for s in steps if s.get("name") == "Propagate checker exit code")["run"]


def test_checker_runs_with_annotations():
    """#363: the action asks the checker for per-finding annotations."""
    assert "--gh-annotations" in _steps()["run"]["run"]


def test_action_installs_no_packages():
    """#351: drift_check is stdlib-only; no pip install in the action."""
    text = ACTION.read_text(encoding="utf-8")
    assert "pip install" not in text
    assert "requirements.txt" not in "".join(s.get("run", "") for s in _steps().values())


def test_output_descriptions_match_behavior():
    """#356: every sticky-issue-action value and the fail-on exit code."""
    outputs = yaml.safe_load(ACTION.read_text(encoding="utf-8"))["outputs"]
    sticky = outputs["sticky-issue-action"]["description"]
    for value in ("created", "updated", "reopened", "closed", "no_op", "failed", "skipped", "unknown"):
        assert value in sticky, value
    assert "fail-on" in outputs["exit-code"]["description"]


def test_pull_request_runs_fail_only_on_errors():
    """#325: a checker PR's verdict must not hinge on fleet warnings."""
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["check"]["steps"] if s.get("id") == "drift")
    assert step["with"]["fail-on"] == "${{ github.event_name == 'pull_request' && 'error' || 'warn' }}"
