"""#160: the VERSION-bump PR gate honours [skip version] anywhere in a
commit message. Runs the job's real script against a throwaway git repo."""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")


def _script() -> str:
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["version-bump-check"]["steps"]
    return next(s for s in steps if s.get("name", "").startswith("Verify VERSION bump"))["run"]


def _git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _run(tmp_path, messages, *, bump_version=False, title="chore: x"):
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("bash and python3 needed")
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    _git(repo, "add", "VERSION")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    for i, parts in enumerate(messages):
        (repo / f"f{i}").write_text(str(i), encoding="utf-8")
        _git(repo, "add", "-A")
        args = []
        for p in parts:
            args += ["-m", p]
        _git(repo, "commit", "-q", *args)
    if bump_version:
        (repo / "VERSION").write_text("1.1.0\n", encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "chore: bump")
    head = _git(repo, "rev-parse", "HEAD")
    env = {**os.environ, "BASE_SHA": base, "HEAD_SHA": head, "PR_TITLE": title,
           "GITHUB_WORKSPACE": str(REPO_ROOT)}
    return subprocess.run([bash, "-c", _script()], cwd=repo, env=env, capture_output=True, text=True)


def test_skip_version_after_a_body_paragraph_is_honoured(tmp_path):
    proc = _run(tmp_path, [["feat: x", "Workflow only change.", "[skip version]"]])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "opted out" in proc.stdout + proc.stderr


def test_skip_version_next_to_signoff_is_honoured(tmp_path):
    proc = _run(tmp_path, [["fix: y", "Explain.\n\n[skip version]\nSigned-off-by: A <a@example.invalid>"]])
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_feat_without_bump_or_skip_fails(tmp_path):
    proc = _run(tmp_path, [["feat: x", "Line one.", "Line two."]])
    assert proc.returncode == 1
    assert "require a VERSION bump" in proc.stdout + proc.stderr


def test_feat_with_version_bump_passes(tmp_path):
    proc = _run(tmp_path, [["feat: x"]], bump_version=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_every_commit_is_parsed_not_only_the_first(tmp_path):
    proc = _run(tmp_path, [["docs: a", "body"], ["fix: second commit", "body"]])
    assert proc.returncode == 1
    log = proc.stdout + proc.stderr
    assert "need  |" in log and "fix: second commit" in log


def test_pr_title_skip_and_need(tmp_path):
    assert _run(tmp_path / "a", [["docs: a"]], title="feat: thing [skip version]").returncode == 0
    assert _run(tmp_path / "b", [["docs: a"]], title="feat: thing").returncode == 1


def test_version_bump_on_main_after_branch_point_does_not_count(tmp_path):
    """#299: main bumped VERSION after the PR branched. The base tip differs
    from the PR head in VERSION, but the PR itself never touched it."""
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("bash and python3 needed")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    _git(repo, "add", "VERSION")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "f").write_text("x", encoding="utf-8")
    _git(repo, "add", "f")
    _git(repo, "commit", "-q", "-m", "feat: no bump of its own")
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "main")
    (repo / "VERSION").write_text("1.1.0\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "chore: release 1.1.0")
    base = _git(repo, "rev-parse", "HEAD")
    env = {**os.environ, "BASE_SHA": base, "HEAD_SHA": head, "PR_TITLE": "feat: no bump of its own",
           "GITHUB_WORKSPACE": str(REPO_ROOT)}
    proc = subprocess.run([bash, "-c", _script()], cwd=repo, env=env, capture_output=True, text=True)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "require a VERSION bump" in proc.stdout + proc.stderr
