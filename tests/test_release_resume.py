"""#287: a release run that fails after pushing the tag must be resumable.

Runs the real "Resume a release..." step of check-version and the release
job's "Create annotated tag" step under bash, with ``gh`` replaced by a shell
function so no network is touched."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")

WORKFLOW = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
CHECK = WORKFLOW["jobs"]["check-version"]
RELEASE = WORKFLOW["jobs"]["release"]


def _step(steps: list, name: str) -> dict:
    return next(s for s in steps if s.get("name") == name)


RESUME = _step(CHECK["steps"], "Resume a release whose tag exists without a GitHub Release")
TAG_STEP = _step(RELEASE["steps"], "Create annotated tag")

GH_EXISTS = 'gh() { return 0; }\n'
GH_MISSING = 'gh() { echo "gh: Not Found (HTTP 404)" >&2; return 1; }\n'
GH_BROKEN = 'gh() { echo "gh: Server Error (HTTP 502)" >&2; return 1; }\n'


def _bash() -> str:
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    return bash


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout


def _repo(tmp_path: Path, tags: list[str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for tag in tags:
        _git(repo, "commit", "-q", "--allow-empty", "-m", f"chore: {tag}")
        _git(repo, "tag", tag)
    return repo


def _run(repo: Path, tmp_path: Path, script: str, env: dict) -> tuple[int, str, dict]:
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    full_env = {**os.environ, "GITHUB_OUTPUT": str(out), "GITHUB_REPOSITORY": "o/r", **env}
    proc = subprocess.run([_bash(), "-c", script], cwd=repo, env=full_env, capture_output=True, text=True)
    outputs = dict(
        line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line
    )
    return proc.returncode, proc.stdout + proc.stderr, outputs


def test_existing_release_is_a_no_op(tmp_path):
    repo = _repo(tmp_path, ["v1.20.0", "v1.21.0"])
    code, log, outputs = _run(repo, tmp_path, GH_EXISTS + RESUME["run"], {"TAG": "v1.21.0"})
    assert code == 0, log
    assert outputs == {}
    assert "nothing to resume" in log


def test_tag_without_release_resumes_with_previous_tag(tmp_path):
    repo = _repo(tmp_path, ["v1.19.0", "v1.20.0", "v1.21.0"])
    code, log, outputs = _run(repo, tmp_path, GH_MISSING + RESUME["run"], {"TAG": "v1.21.0"})
    assert code == 0, log
    assert outputs == {"missing": "true", "previous-tag": "v1.20.0"}


def test_first_tag_without_release_resumes_with_no_previous_tag(tmp_path):
    repo = _repo(tmp_path, ["v1.0.0"])
    code, log, outputs = _run(repo, tmp_path, GH_MISSING + RESUME["run"], {"TAG": "v1.0.0"})
    assert code == 0, log
    assert outputs == {"missing": "true", "previous-tag": ""}


def test_lookup_error_other_than_404_fails(tmp_path):
    repo = _repo(tmp_path, ["v1.21.0"])
    code, log, outputs = _run(repo, tmp_path, GH_BROKEN + RESUME["run"], {"TAG": "v1.21.0"})
    assert code == 1, log
    assert "HTTP 502" in log
    assert outputs == {}


def test_resume_only_runs_when_compare_said_no_release():
    assert RESUME["if"] == "steps.compare.outputs.should-release == 'false'"
    outputs = CHECK["outputs"]
    assert "steps.resume.outputs.missing == 'true'" in outputs["should-release"]
    assert "steps.compare.outputs.should-release == 'true'" in outputs["should-release"]
    assert outputs["previous-tag"].startswith("${{ steps.resume.outputs.previous-tag ||")


def _origin_and_clone(tmp_path: Path) -> tuple[Path, Path]:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(origin), str(clone))
    _git(clone, "commit", "-q", "--allow-empty", "-m", "chore: base")
    _git(clone, "push", "-q", "origin", "HEAD")
    return origin, clone


def test_tag_step_creates_and_pushes_a_new_tag(tmp_path):
    origin, clone = _origin_and_clone(tmp_path)
    code, log, _ = _run(clone, tmp_path, TAG_STEP["run"], {"TAG": "v1.21.0"})
    assert code == 0, log
    assert "v1.21.0" in _git(origin, "tag", "--list")


def test_tag_step_leaves_an_existing_tag_alone(tmp_path):
    origin, clone = _origin_and_clone(tmp_path)
    _git(clone, "tag", "v1.21.0")
    tagged = _git(clone, "rev-parse", "v1.21.0").strip()
    _git(clone, "commit", "-q", "--allow-empty", "-m", "chore: later")
    code, log, _ = _run(clone, tmp_path, TAG_STEP["run"], {"TAG": "v1.21.0"})
    assert code == 0, log
    assert "already exists" in log
    assert _git(clone, "rev-parse", "v1.21.0").strip() == tagged
    assert "v1.21.0" not in _git(origin, "tag", "--list")
