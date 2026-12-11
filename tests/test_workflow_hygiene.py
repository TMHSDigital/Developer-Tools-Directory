"""Enforce the conventions in .github/workflows/README.md on every
workflow: top-level ``permissions: {}`` with job-level grants, and no
``${{ }}`` expressions expanded inside ``run:`` shell source (DTD#117)."""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = sorted(
    (Path(__file__).resolve().parent.parent / ".github" / "workflows").glob("*.yml")
)


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_top_level_permissions_are_empty(path: Path):
    doc = _load(path)
    assert doc.get("permissions") == {}, f"{path.name}: top-level permissions must be {{}}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_expressions_inside_run(path: Path):
    doc = _load(path)
    offenders = []
    for job_name, job in (doc.get("jobs") or {}).items():
        for step in job.get("steps") or []:
            if "${{" in (step.get("run") or ""):
                offenders.append(f"{job_name}: {step.get('name') or step.get('run', '')[:40]}")
    assert not offenders, f"{path.name}: move expressions to env: {offenders}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_has_a_timeout(path: Path):
    """#261: a hung step must not run for the 6-hour default."""
    for name, job in (_load(path).get("jobs") or {}).items():
        if "uses" in job:  # reusable-workflow call: the callee sets it
            continue
        assert isinstance(job.get("timeout-minutes"), int), f"{path.name}: {name} has no timeout-minutes"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_pull_request_target(path: Path):
    """#258: no privileged PR trigger; label-sync labels PRs."""
    doc = _load(path)
    triggers = doc.get(True) or doc.get("on") or {}
    assert "pull_request_target" not in triggers, path.name


def test_drafter_config_has_no_autolabeler():
    config = _load(Path(__file__).resolve().parent.parent / ".github" / "release-drafter.yml")
    assert "autolabeler" not in config
    assert config["categories"], "release categories still come from labels"
