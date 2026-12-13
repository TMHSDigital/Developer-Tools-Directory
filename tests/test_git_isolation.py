"""#354: tests that drive git ignore the contributor's own git config, so a
global ``commit.gpgsign``/``tag.gpgsign`` (or a broken signing program)
cannot make them fail or prompt."""
from __future__ import annotations

import subprocess

from tests.conftest import git, git_env


def _hostile_global(tmp_path, monkeypatch):
    cfg = tmp_path / "hostile.gitconfig"
    cfg.write_text(
        "[commit]\n\tgpgsign = true\n[tag]\n\tgpgsign = true\n"
        "[gpg]\n\tprogram = a-signing-program-that-does-not-exist\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))


def test_git_helper_commits_and_tags_despite_global_signing(tmp_path, monkeypatch):
    _hostile_global(tmp_path, monkeypatch)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: init")
    git(repo, "tag", "-a", "v1.0.0", "-m", "Release v1.0.0")
    assert git(repo, "tag").split() == ["v1.0.0"]


def test_git_env_turns_signing_off_for_child_processes(tmp_path, monkeypatch):
    _hostile_global(tmp_path, monkeypatch)
    env = git_env()
    for key in ("commit.gpgsign", "tag.gpgsign"):
        got = subprocess.run(
            ["git", "config", "--get", key], cwd=tmp_path, env=env,
            capture_output=True, text=True,
        ).stdout.strip()
        assert got == "false", key
    gpg = subprocess.run(
        ["git", "config", "--get", "gpg.program"], cwd=tmp_path, env=env,
        capture_output=True, text=True,
    )
    assert gpg.stdout.strip() == ""
