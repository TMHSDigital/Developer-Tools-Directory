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

STUB = """import json, sys
from pathlib import Path
with open(Path(__file__).with_name("argv.log"), "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if "--output" in sys.argv:
    out = sys.argv[sys.argv.index("--output") + 1]
    if out not in ("-", "/dev/null"):
        Path(out).write_text('{"summary": {"errors": 0, "warnings": 0}}', encoding="utf-8")
if "--update-sticky-issue" in sys.argv:
    print("Sticky issue: updated")
sys.exit(0)
"""


def _steps():
    return {s.get("id"): s for s in yaml.safe_load(ACTION.read_text(encoding="utf-8"))["runs"]["steps"]}


def _run_step(step_id: str, tmp_path, **env):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    work = tmp_path / "checker"
    (work / "scripts" / "drift_check").mkdir(parents=True)
    (work / "scripts" / "drift_check" / "cli.py").write_text(STUB, encoding="utf-8")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python").write_text(f'#!/usr/bin/env bash\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    os.chmod(shim / "python", 0o755)
    out = tmp_path / "gh_output"
    out.write_text("", encoding="utf-8")
    script = _steps()[step_id]["run"].replace("/tmp/drift-findings.json", str(tmp_path / "findings.json"))
    full_env = {
        **os.environ,
        "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(out),
        "GITHUB_WORKSPACE": str(tmp_path),
        "INPUT_MODE": "all",
        "INPUT_CALLER_PATH": ".",
        "INPUT_FORMAT": "json",
        "INPUT_REPOS": "",
        "META_SHA": "abc",
        "DRIFT_CHECK_ISSUES_TOKEN": "x",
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
    proc, calls, out = _run_step("sticky", tmp_path, INPUT_REPOS="bounty-radar-mcp")
    assert proc.returncode == 0
    assert calls == []
    assert "action=skipped" in out


def test_full_run_writes_the_sticky_issue(tmp_path):
    proc, calls, out = _run_step("sticky", tmp_path)
    assert proc.returncode == 0
    assert any('"--update-sticky-issue"' in c for c in calls)
    assert "action=updated" in out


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
