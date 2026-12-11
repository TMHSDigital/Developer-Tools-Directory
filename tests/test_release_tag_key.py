"""#281: v* tags are protected by a ruleset whose only bypass actor is deploy
keys, so the release job must push tags over SSH with RELEASE_TAG_KEY, and
no other workflow may reference that secret."""
from __future__ import annotations

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")

WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SECRET = "secrets.RELEASE_TAG_KEY"


def test_release_job_checks_out_with_the_deploy_key():
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    checkout = workflow["jobs"]["release"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["ssh-key"] == "${{ %s }}" % SECRET
    assert checkout["with"].get("persist-credentials", True) is True


def test_only_the_release_job_references_the_key():
    users = []
    for path in sorted(WORKFLOWS.glob("*.yml")) + sorted((REPO_ROOT / ".github" / "actions").glob("*/action.yml")):
        if SECRET in path.read_text(encoding="utf-8"):
            users.append(path.name)
    assert users == ["release.yml"]
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    jobs = [name for name, job in workflow["jobs"].items() if SECRET in yaml.safe_dump(job)]
    assert jobs == ["release"]
