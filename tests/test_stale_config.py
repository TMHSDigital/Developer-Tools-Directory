"""#161: stale workflows never stale or close Dependabot PRs. A closed
Dependabot PR is not re-proposed, so the update would be lost."""
from __future__ import annotations

import subprocess
import sys

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")


def _with(job):
    return next(s["with"] for s in job["steps"] if "actions/stale" in s.get("uses", ""))


def _labels(value: str) -> set[str]:
    return {x.strip() for x in str(value).split(",") if x.strip()}


def test_meta_stale_jobs_exempt_dependabot_and_do_not_overlap():
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "stale.yml").read_text(encoding="utf-8"))
    issues, prs = _with(wf["jobs"]["stale-issues"]), _with(wf["jobs"]["stale-prs"])
    assert {"dependencies", "github_actions", "python"} <= _labels(prs["exempt-pr-labels"])
    assert issues["days-before-pr-stale"] == -1 and issues["days-before-pr-close"] == -1
    assert prs["days-before-issue-stale"] == -1 and prs["days-before-issue-close"] == -1


def test_scaffold_stale_exempts_dependabot(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scaffold" / "create-tool.py"), "--name", "Stale Probe",
         "--description", "t", "--no-register", "--output", str(tmp_path)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    wf = yaml.safe_load((tmp_path / "stale-probe" / ".github" / "workflows" / "stale.yml").read_text(encoding="utf-8"))
    job = next(iter(wf["jobs"].values()))
    assert "dependencies" in _labels(_with(job)["exempt-pr-labels"])
