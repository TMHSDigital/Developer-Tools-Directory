"""Tests for ``build_remote_snapshot`` and the sparse-checkout helper.

Most tests mock ``subprocess.run`` so we never actually clone anything.
The optional integration test (gated on ``DRIFT_CHECK_INTEGRATION_TOKEN``)
exercises a real sparse-checkout against CFX-Developer-Tools and verifies
the snapshot matches what ``build_local_snapshot`` produces against a full
clone of the same repo made into a temp directory.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.drift_check.config import load_config
from scripts.drift_check.semver import parse_version
from scripts.drift_check.snapshot import (
    SPARSE_PATHS,
    RemoteSnapshotError,
    build_remote_snapshot,
)


META = parse_version("1.6.3")


def _cfg():
    return load_config(Path("does-not-exist.json"))


class _FakeRun:
    """Records every subprocess.run invocation and returns scripted
    results."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((tuple(args), kwargs))
        if self.results:
            rc, stdout, stderr = self.results.pop(0)
        else:
            rc, stdout, stderr = 0, "", ""

        class _Result:
            returncode = rc
            stdout = ""
            stderr = ""

        result = _Result()
        result.returncode = rc
        result.stdout = stdout
        result.stderr = stderr
        return result


def test_remote_snapshot_issues_correct_git_commands(tmp_path: Path):
    fake = _FakeRun([
        (0, "", ""),  # clone
        (0, "", ""),  # sparse-checkout set
    ])
    # Patch tempfile so we know exactly which tempdir gets used.
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        snap = build_remote_snapshot(
            repo_slug="CFX-Developer-Tools",
            meta_version=META,
            meta_commit="sha",
            config=_cfg(),
            gh_token="ghp_test",
        )

    assert snap.slug == "CFX-Developer-Tools"
    # Empty fixture dir => unknown repo_type
    assert snap.repo_type == "unknown"
    # Tempdir was cleaned up
    assert not sparse_dir.exists()

    # Verify clone command shape
    clone_args = fake.calls[0][0]
    assert clone_args[0] == "git"
    assert clone_args[1] == "clone"
    assert "--filter=blob:none" in clone_args
    assert "--sparse" in clone_args
    assert "--depth" in clone_args
    # Token must never be in argv; it travels in the env-config header.
    assert "ghp_test" not in " ".join(clone_args)
    url = [a for a in clone_args if a.startswith("https://")]
    assert url == ["https://github.com/TMHSDigital/CFX-Developer-Tools.git"]
    clone_env = fake.calls[0][1]["env"]
    assert clone_env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert clone_env["GIT_CONFIG_VALUE_0"].startswith("AUTHORIZATION: basic ")
    assert "ghp_test" not in clone_env["GIT_CONFIG_VALUE_0"]
    assert fake.calls[0][1]["timeout"] > 0

    # Verify sparse-checkout uses --no-cone (required for file-level
    # patterns like AGENTS.md) and includes all SPARSE_PATHS
    sparse_args = fake.calls[1][0]
    assert sparse_args[1] == "sparse-checkout"
    assert sparse_args[2] == "set"
    assert "--no-cone" in sparse_args
    for p in SPARSE_PATHS:
        assert p in sparse_args


def test_remote_snapshot_cleans_up_on_clone_failure(tmp_path: Path):
    # Authenticated clone fails, and so does the anonymous retry (#260).
    fake = _FakeRun([(128, "", "fatal: repository not found"), (128, "", "fatal: repository not found")])
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        with pytest.raises(RemoteSnapshotError) as exc_info:
            build_remote_snapshot(
                repo_slug="missing-repo",
                meta_version=META,
                meta_commit="sha",
                config=_cfg(),
                gh_token="ghp_test",
            )
    assert "repository not found" in str(exc_info.value).lower() or "rc=128" in str(exc_info.value)
    # Tempdir must be cleaned up even on error
    assert not sparse_dir.exists()


def test_remote_snapshot_cleans_up_on_sparse_failure(tmp_path: Path):
    fake = _FakeRun([
        (0, "", ""),         # clone OK
        (1, "", "bad path"),  # sparse-checkout FAIL
    ])
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        with pytest.raises(RemoteSnapshotError):
            build_remote_snapshot(
                repo_slug="x",
                meta_version=META,
                meta_commit="sha",
                config=_cfg(),
                gh_token="ghp_test",
            )
    assert not sparse_dir.exists()


def _auth_sent(kwargs) -> bool:
    env = kwargs.get("env") or {}
    return "GIT_CONFIG_VALUE_0" in env


def test_empty_token_clones_without_credentials(tmp_path: Path):
    """#260: every registry repo is public, so no token means an anonymous
    clone, not an error."""
    fake = _FakeRun([(0, "", ""), (0, "", "")])
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        build_remote_snapshot(repo_slug="x", meta_version=META, meta_commit="sha",
                              config=_cfg(), gh_token="   ")
    clone_args, clone_kwargs = fake.calls[0]
    assert "clone" in clone_args and not _auth_sent(clone_kwargs)
    assert not sparse_dir.exists()


def test_rejected_token_falls_back_to_an_anonymous_clone(tmp_path: Path, capsys):
    """#260: an expired token must not fail a public repo."""
    fake = _FakeRun([(128, "", "fatal: could not read Username"), (0, "", ""), (0, "", "")])
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        build_remote_snapshot(repo_slug="x", meta_version=META, meta_commit="sha",
                              config=_cfg(), gh_token="ghp_expired")
    (first, first_kw), (second, second_kw) = fake.calls[0], fake.calls[1]
    assert "clone" in first and _auth_sent(first_kw)
    assert "clone" in second and not _auth_sent(second_kw)
    err = capsys.readouterr().err
    assert "token was rejected" in err and "ghp_expired" not in err


def test_clone_failure_message_never_contains_token(tmp_path: Path):
    """git can echo the remote or auth details on failure; the raised
    error must mask the token either way."""
    fake = _FakeRun([(128, "", "fatal: auth failed for ghp_secret_value"), (128, "", "fatal: not found")])
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        with pytest.raises(RemoteSnapshotError) as exc_info:
            build_remote_snapshot(
                repo_slug="x",
                meta_version=META,
                meta_commit="sha",
                config=_cfg(),
                gh_token="ghp_secret_value",
            )
    assert "ghp_secret_value" not in str(exc_info.value)
    assert "***" in str(exc_info.value)


@pytest.mark.skipif(
    not os.environ.get("DRIFT_CHECK_INTEGRATION_TOKEN"),
    reason="set DRIFT_CHECK_INTEGRATION_TOKEN to run real sparse-checkout test",
)
def test_remote_matches_local_for_cfx(tmp_path):
    """Real sparse-checkout against CFX-Developer-Tools and compare against
    a plain clone of the same repo made into tmp_path (no machine-specific
    checkout is assumed)."""
    from scripts.drift_check.snapshot import build_local_snapshot
    token = os.environ["DRIFT_CHECK_INTEGRATION_TOKEN"]
    clone = tmp_path / "CFX-Developer-Tools"
    subprocess.run(
        ["git", "clone", "--quiet", "--depth", "1",
         "https://github.com/TMHSDigital/CFX-Developer-Tools.git", str(clone)],
        check=True, capture_output=True, text=True, timeout=300,
    )

    remote = build_remote_snapshot(
        repo_slug="CFX-Developer-Tools",
        meta_version=META,
        meta_commit="sha",
        config=_cfg(),
        gh_token=token,
    )
    local = build_local_snapshot(
        repo_path=clone,
        meta_version=META,
        meta_commit="sha",
        config=_cfg(),
    )

    # Same files, same repo_type. Content may differ if local has
    # uncommitted changes - compare file paths and signal counts only.
    assert remote.repo_type == local.repo_type
    assert set(remote.files.keys()) == set(local.files.keys())
    assert sum(1 for f in remote.files.values() if f.signal) == \
           sum(1 for f in local.files.values() if f.signal)


def test_cli_remote_without_a_token_warns_and_proceeds(monkeypatch, capsys):
    """#260: --remote/--all no longer exits 2 without a token."""
    from scripts.drift_check import cli

    seen = {}

    def fake_snapshot(**kwargs):
        seen["token"] = kwargs.get("gh_token")
        raise RemoteSnapshotError("offline in test")

    monkeypatch.delenv("DRIFT_CHECK_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(cli, "build_remote_snapshot", fake_snapshot)
    rc = cli.main(["--remote", "TMHSDigital/x"])
    err = capsys.readouterr().err
    assert "cloning without credentials" in err
    assert seen["token"] == ""
    assert rc == 2  # the only repo failed to snapshot: a tool error, as before
