"""#185: the meta release's version check orders prereleases below their
release, and a prerelease never moves the floating tags. Runs the real
"Read VERSION and compare with latest tag" step under bash."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")

WORKFLOW = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))


def _step(job: str, name: str) -> dict:
    return next(s for s in WORKFLOW["jobs"][job]["steps"] if s.get("name") == name)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _compare(tmp_path: Path, tags: list[str], version: str) -> tuple[int, dict, str]:
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "commit", "-q", "--allow-empty", "-m", "init")
    for tag in tags:
        _git(repo, "tag", tag)
    (repo / "VERSION").write_text(version + "\n", encoding="utf-8")
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    env = {**os.environ, "GITHUB_OUTPUT": str(out)}
    script = _step("check-version", "Read VERSION and compare with latest tag")["run"]
    proc = subprocess.run([bash, "-c", script], cwd=repo, env=env, capture_output=True, text=True)
    outputs = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)
    return proc.returncode, outputs, proc.stdout + proc.stderr


def test_final_release_after_its_prerelease(tmp_path):
    code, out, log = _compare(tmp_path, ["v1.20.0", "v1.21.0-rc1"], "1.21.0")
    assert code == 0, log
    assert out["should-release"] == "true" and out["previous-tag"] == "v1.21.0-rc1"
    assert out["prerelease"] == "false"


def test_prerelease_is_flagged(tmp_path):
    code, out, log = _compare(tmp_path, ["v1.20.0"], "1.21.0-rc1")
    assert code == 0, log
    assert out["should-release"] == "true" and out["prerelease"] == "true"


def test_first_ever_prerelease_is_flagged(tmp_path):
    code, out, log = _compare(tmp_path, [], "0.1.0-alpha.1")
    assert code == 0, log
    assert out["prerelease"] == "true"


def test_latest_tag_is_the_release_not_its_prerelease(tmp_path):
    code, out, log = _compare(tmp_path, ["v1.21.0-rc1", "v1.21.0"], "1.21.0")
    assert code == 0, log
    assert out["should-release"] == "false"


def test_version_still_must_not_decrease(tmp_path):
    code, _out, log = _compare(tmp_path, ["v1.21.0"], "1.21.0-rc2")
    assert code == 1 and "must not decrease" in log


def test_prerelease_does_not_move_floating_tags():
    assert _step("release", "Update floating major and major.minor tags")["if"] == \
        "needs.check-version.outputs.prerelease != 'true'"
    assert "--prerelease" in _step("release", "Create GitHub Release")["run"]
