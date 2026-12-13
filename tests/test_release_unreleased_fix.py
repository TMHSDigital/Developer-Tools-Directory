"""#282: when VERSION already equals the latest tag, a feat/fix that landed
after that tag (two PRs made the same bump) must fail the release check
instead of shipping in no release. Runs the real "Read VERSION and compare
with latest tag" step under bash."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, git, git_env

yaml = pytest.importorskip("yaml")

WORKFLOW = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
SCRIPT = next(
    s for s in WORKFLOW["jobs"]["check-version"]["steps"]
    if s.get("name") == "Read VERSION and compare with latest tag"
)["run"]


def _git(repo: Path, *args: str) -> None:
    git(repo, *args)


def _run(tmp_path: Path, after_tag: list[str]) -> tuple[int, str]:
    """Tag v1.21.0 with VERSION 1.21.0, add commits with the given messages
    (VERSION unchanged), then run the check on HEAD."""
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("bash and python3 needed")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "VERSION").write_text("1.21.0\n", encoding="utf-8")
    _git(repo, "add", "VERSION")
    _git(repo, "commit", "-q", "-m", "fix: a (released)")
    _git(repo, "tag", "v1.21.0")
    for message in after_tag:
        _git(repo, "commit", "-q", "--allow-empty", "-m", message)
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    env = git_env(GITHUB_OUTPUT=str(out), GITHUB_WORKSPACE=str(REPO_ROOT))
    proc = subprocess.run([bash, "-c", SCRIPT], cwd=repo, env=env, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def test_fix_landing_under_an_existing_tag_fails(tmp_path):
    code, log = _run(tmp_path, ["fix: b (same bump as a)"])
    assert code == 1, log
    assert "already released as v1.21.0" in log and "fix: b" in log


def test_feat_with_scope_and_bang_is_caught(tmp_path):
    code, log = _run(tmp_path, ["feat(cli)!: new flag"])
    assert code == 1, log


@pytest.mark.parametrize("messages", [
    [],
    ["docs: typo", "chore(deps): bump x"],
    ["fix: workflow only [skip version]"],
    ["fix: body opt-out\n\nworkflow-only change [skip version]"],
], ids=["no-commits", "non-feat-fix", "skip-in-subject", "skip-in-body"])
def test_nothing_unreleased_is_a_green_no_op(tmp_path, messages):
    code, log = _run(tmp_path, messages)
    assert code == 0, log
    assert "No release needed" in log
