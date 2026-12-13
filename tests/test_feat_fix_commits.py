"""#318: the meta repo's feat/fix rule lives in scripts/feat_fix_commits.py,
called by validate.yml (version-bump-check) and release.yml (the "already
released" guard). Unit tests for the rule plus a run against a real git log."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts import feat_fix_commits as ffc
from tests.conftest import REPO_ROOT, git, git_env

SCRIPT = REPO_ROOT / "scripts" / "feat_fix_commits.py"


@pytest.mark.parametrize("subject", [
    "feat: x", "fix: y", "FEAT: upper", "Fix(scope): z", "feat(cli)!: breaking",
    "fix!: bang", "feat(a b): spaced scope",
])
def test_feat_and_fix_need_a_release(subject):
    assert ffc.classify(subject) == "need"


@pytest.mark.parametrize("subject", [
    "docs: x", "chore(deps): bump", "refactor: feat: nested", " feat: leading space",
    "feature: no", "fixup: no", "feat x", "feat(scope: unclosed", "revert: fix: y",
])
def test_other_subjects_do_not(subject):
    assert ffc.classify(subject) == "ok"


@pytest.mark.parametrize("subject,body", [
    ("feat: x [skip version]", ""),
    ("fix: y", "Workflow only.\n\n[skip version]\nSigned-off-by: A <a@example.invalid>"),
    ("docs: z", "[skip version]"),
])
def test_skip_version_anywhere_opts_out(subject, body):
    assert ffc.classify(subject, body) == "skip"


def test_skip_marker_is_case_and_spelling_exact():
    assert ffc.classify("fix: y", "[Skip Version]") == "need"
    assert ffc.classify("fix: y", "skip version") == "need"


def test_parse_log_keeps_multiline_bodies_and_every_record():
    raw = (
        "a" * 40 + "\x1ffeat: one\x1fline 1\nline 2\n\n[skip version]\n\x1e\n"
        + "b" * 40 + "\x1ffix: two\x1f\x1e"
    )
    commits = ffc.parse_log(raw)
    assert [c.subject for c in commits] == ["feat: one", "fix: two"]
    assert "[skip version]" in commits[0].body
    assert commits[1].sha == "b" * 40 and commits[1].body == ""


def test_needing_release_lists_title_and_commits_and_logs_verdicts():
    commits = [
        ffc.Commit("1" * 40, "fix: a"),
        ffc.Commit("2" * 40, "feat: b", "[skip version]"),
        ffc.Commit("3" * 40, "docs: c"),
    ]
    log: list[str] = []
    needed = ffc.needing_release(commits, "feat: title", log.append)
    assert needed == ["  PR title feat: title", "  1111111 fix: a"]
    assert log[0] == "need  | PR title | feat: title"
    assert log[2].startswith("skip  | 2222222 | feat: b") and "opted out" in log[2]
    assert log[3] == "ok    | 3333333 | docs: c"


def test_title_alone_is_checked_with_no_commits():
    assert ffc.needing_release([], "fix: t") == ["  PR title fix: t"]
    assert ffc.needing_release([], "fix: t [skip version]") == []
    assert ffc.needing_release([]) == []


def _repo(tmp_path: Path, messages: list[str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "commit", "-q", "--allow-empty", "-m", "fix: released")
    git(repo, "tag", "v1.0.0")
    for message in messages:
        git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return repo


def _cli(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=repo, env=git_env(),
        capture_output=True, text=True,
    )


def test_cli_prints_only_what_needs_a_release(tmp_path):
    repo = _repo(tmp_path, ["docs: a", "fix: b\n\nbody\n\n[skip version]", "feat(x)!: c", "fix: d"])
    proc = _cli(repo, "v1.0.0..HEAD", "--verbose")
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert [line.split(" ", 3)[-1] for line in lines] == ["fix: d", "feat(x)!: c"]
    assert "opted out" in proc.stderr and "ok    |" in proc.stderr


def test_cli_prints_nothing_when_nothing_needs_a_release(tmp_path):
    repo = _repo(tmp_path, ["docs: a", "chore: b"])
    proc = _cli(repo, "v1.0.0..HEAD")
    assert proc.returncode == 0 and proc.stdout == "" and proc.stderr == ""


def test_cli_title_starting_with_a_dash_is_not_a_flag(tmp_path):
    repo = _repo(tmp_path, [])
    proc = _cli(repo, "v1.0.0..HEAD", "--title=--help fix: odd")
    assert proc.returncode == 0 and proc.stdout == "", proc.stdout + proc.stderr


def test_cli_fails_when_git_fails(tmp_path):
    repo = _repo(tmp_path, [])
    proc = _cli(repo, "v9.9.9..HEAD")
    assert proc.returncode == 2
    assert "::error::" in proc.stderr
