"""Jobs that hold write credentials (the tag deploy key, the sync app key)
run only from main, including manual workflow_dispatch runs, and the release
version check runs only from main too."""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
KEYS = ("secrets.RELEASE_TAG_KEY", "secrets.SYNC_APP_PRIVATE_KEY")
MAIN_ONLY = "github.ref == 'refs/heads/main'"


def _jobs_using_keys():
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in (doc.get("jobs") or {}).items():
            if any(key in yaml.safe_dump(job) for key in KEYS):
                found.append((path.name, name, job))
    return found


def test_credentialed_jobs_exist():
    names = {(f, j) for f, j, _ in _jobs_using_keys()}
    assert ("release.yml", "release") in names
    assert ("sync.yml", "sync") in names
    assert ("catalog-refresh.yml", "refresh") in names


@pytest.mark.parametrize("wf,job_name,job", _jobs_using_keys(), ids=lambda v: v if isinstance(v, str) else "")
def test_credentialed_job_runs_from_main_only(wf, job_name, job):
    condition = str(job.get("if", ""))
    assert MAIN_ONLY in condition, f"{wf}:{job_name} must be limited to main"
    assert "||" not in condition, f"{wf}:{job_name}: an || could bypass the main-only guard"


def test_release_version_check_runs_from_main_only():
    doc = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    condition = str(doc["jobs"]["check-version"].get("if", ""))
    assert MAIN_ONLY in condition and "||" not in condition
