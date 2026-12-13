"""Tests for the Session C CLI flags: --remote, --all, --gh-token,
--update-sticky-issue."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.drift_check import cli
from tests.conftest import FIXTURES


@pytest.fixture
def meta_repo(tmp_path: Path) -> Path:
    root = tmp_path / "meta"
    root.mkdir()
    (root / "STANDARDS_VERSION").write_text("1.6.3", encoding="utf-8")
    (root / "standards").mkdir()
    (root / "standards" / "required-refs.json").write_text(
        '{"version": 1, "requirements": {"cursor-plugin": {}, "mcp-server": {}}}',
        encoding="utf-8",
    )
    (root / "registry.json").write_text(
        json.dumps([
            {"repo": "TMHSDigital/Alpha", "status": "active"},
            {"repo": "TMHSDigital/Beta", "status": "active"},
            {"repo": "TMHSDigital/Stale", "status": "archived"},
            {"repo": "TMHSDigital/Fresh", "status": "experimental"},
            {"repo": "TMHSDigital/Old", "status": "deprecated"},
        ]),
        encoding="utf-8",
    )
    return root


def _base(meta_repo: Path) -> list[str]:
    return ["--meta-repo", str(meta_repo), "--config", "nonexistent.json"]


def test_remote_without_token_warns_and_clones_anonymously(capsys, meta_repo: Path, monkeypatch):
    """#260: no token is a warning and an anonymous clone, not an error.
    build_remote_snapshot is patched so the test never touches the network
    (#353)."""
    monkeypatch.delenv("DRIFT_CHECK_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seen = []

    def fake_remote(repo_slug, **kw):
        seen.append((repo_slug, kw["gh_token"]))
        from scripts.drift_check.models import RepoConfig, RepoSnapshot
        return RepoSnapshot(
            slug=repo_slug, repo_type="cursor-plugin", files={},
            meta_version=kw["meta_version"], meta_commit=kw["meta_commit"],
            config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
        )

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=fake_remote):
        rc = cli.main(["--remote", "TMHSDigital/Alpha", *_base(meta_repo)])
    assert seen == [("Alpha", "")], "one anonymous (empty-token) clone attempt"
    assert "warning: no --gh-token" in capsys.readouterr().err
    assert rc == 0


def test_all_without_registry_errors(capsys, tmp_path: Path):
    bare = tmp_path / "bare-meta"
    bare.mkdir()
    (bare / "STANDARDS_VERSION").write_text("1.6.3", encoding="utf-8")
    rc = cli.main([
        "--all",
        "--meta-repo", str(bare),
        "--config", "nonexistent.json",
        "--gh-token", "x",
    ])
    assert rc == 2
    assert "registry.json" in capsys.readouterr().err


def test_all_expands_live_repos(capsys, meta_repo: Path):
    """--all without a working network would normally fail at sparse-checkout.
    We patch build_remote_snapshot to verify the expansion logic only."""
    seen = []

    def fake_remote(repo_slug, **kw):
        seen.append((repo_slug, kw["owner"]))
        from scripts.drift_check.models import RepoConfig, RepoSnapshot
        return RepoSnapshot(
            slug=repo_slug,
            repo_type="cursor-plugin",
            files={},
            meta_version=kw["meta_version"],
            meta_commit=kw["meta_commit"],
            config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
        )

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=fake_remote):
        rc = cli.main(["--all", "--gh-token", "x", *_base(meta_repo)])
    # 2 active entries; archived is skipped
    # Every live repo, including experimental; retired statuses excluded.
    assert {s for s, _ in seen} == {"Alpha", "Beta", "Fresh"}
    assert all(o == "TMHSDigital" for _, o in seen)
    # Empty snapshots have no findings -> exit 0
    assert rc == 0


def test_remote_slug_without_owner_defaults_to_TMHSDigital(meta_repo: Path):
    seen = []

    def fake_remote(repo_slug, **kw):
        seen.append((repo_slug, kw["owner"]))
        from scripts.drift_check.models import RepoConfig, RepoSnapshot
        return RepoSnapshot(
            slug=repo_slug, repo_type="cursor-plugin", files={},
            meta_version=kw["meta_version"], meta_commit=kw["meta_commit"],
            config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
        )

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=fake_remote):
        cli.main(["--remote", "Foo-Bar", "--gh-token", "x", *_base(meta_repo)])
    assert seen == [("Foo-Bar", "TMHSDigital")]


def test_remote_slug_with_owner_parses(meta_repo: Path):
    seen = []

    def fake_remote(repo_slug, **kw):
        seen.append((repo_slug, kw["owner"]))
        from scripts.drift_check.models import RepoConfig, RepoSnapshot
        return RepoSnapshot(
            slug=repo_slug, repo_type="cursor-plugin", files={},
            meta_version=kw["meta_version"], meta_commit=kw["meta_commit"],
            config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
        )

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=fake_remote):
        cli.main(["--remote", "OtherOrg/Foo", "--gh-token", "x", *_base(meta_repo)])
    assert seen == [("Foo", "OtherOrg")]


def test_token_env_fallback(meta_repo: Path, monkeypatch):
    monkeypatch.setenv("DRIFT_CHECK_TOKEN", "from-env")
    seen = []

    def fake_remote(repo_slug, **kw):
        seen.append(kw["gh_token"])
        from scripts.drift_check.models import RepoConfig, RepoSnapshot
        return RepoSnapshot(
            slug=repo_slug, repo_type="cursor-plugin", files={},
            meta_version=kw["meta_version"], meta_commit=kw["meta_commit"],
            config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
        )

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=fake_remote):
        cli.main(["--remote", "Alpha", *_base(meta_repo)])
    assert seen == ["from-env"]


def test_update_sticky_issue_invokes_upsert(capsys, meta_repo: Path):
    # Use clean_repo locally so there's nothing to flag => sticky upsert
    # is called with no findings (no_op state).
    captured = {}

    def fake_upsert(snapshots, findings, meta_commit, **kw):
        captured["snapshots"] = list(snapshots)
        captured["findings"] = list(findings)
        captured["meta_commit"] = meta_commit
        captured["repo"] = kw.get("repo")
        return ("no_op", None)

    with patch("scripts.drift_check.cli.issue.upsert_sticky_issue", side_effect=fake_upsert):
        rc = cli.main([
            "--local", str(FIXTURES / "clean_repo"),
            "--update-sticky-issue",
            "--gh-token", "x",
            "--meta-commit", "deadbeef",
            *_base(meta_repo),
        ])
    assert rc == 0
    assert captured["meta_commit"] == "deadbeef"
    assert captured["repo"] == "TMHSDigital/Developer-Tools-Directory"
    out = capsys.readouterr().out
    assert "Sticky issue: no_op" in out


@pytest.mark.parametrize(
    "extra_args, env, expected",
    [
        ([], {}, "clone-tok"),
        (["--issues-token", "flag-tok"], {}, "flag-tok"),
        ([], {"DRIFT_CHECK_ISSUES_TOKEN": "env-tok"}, "env-tok"),
    ],
)
def test_sticky_issue_token_precedence(meta_repo: Path, monkeypatch, extra_args, env, expected):
    """Sticky writes use --issues-token, then $DRIFT_CHECK_ISSUES_TOKEN, then
    the clone token, so the composite action can keep a PAT for clones and
    the workflow GITHUB_TOKEN for issue edits."""
    monkeypatch.delenv("DRIFT_CHECK_ISSUES_TOKEN", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    seen = {}

    def fake_upsert(snapshots, findings, meta_commit, **kw):
        seen["token"] = kw.get("gh_token")
        return ("no_op", None)

    with patch("scripts.drift_check.cli.issue.upsert_sticky_issue", side_effect=fake_upsert):
        cli.main([
            "--local", str(FIXTURES / "clean_repo"),
            "--update-sticky-issue",
            "--gh-token", "clone-tok",
            *extra_args,
            *_base(meta_repo),
        ])
    assert seen["token"] == expected


def test_update_sticky_issue_without_token_errors(capsys, meta_repo: Path, monkeypatch):
    monkeypatch.delenv("DRIFT_CHECK_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    rc = cli.main([
        "--local", str(FIXTURES / "clean_repo"),
        "--update-sticky-issue",
        *_base(meta_repo),
    ])
    assert rc == 2
    assert "gh-token" in capsys.readouterr().err.lower()


def test_update_sticky_issue_propagates_runtime_error(meta_repo: Path):
    def fake_upsert(*a, **kw):
        raise RuntimeError("gh failed")

    with patch("scripts.drift_check.cli.issue.upsert_sticky_issue", side_effect=fake_upsert):
        rc = cli.main([
            "--local", str(FIXTURES / "clean_repo"),
            "--update-sticky-issue",
            "--gh-token", "x",
            *_base(meta_repo),
        ])
    assert rc == 2


# ------------- #162: one pass, per-repo failures do not abort --------------

from scripts.drift_check.snapshot import RemoteSnapshotError, build_local_snapshot  # noqa: E402


def _fake_remote(failing: set[str]):
    def build(repo_slug, meta_version, meta_commit, config, gh_token, **kw):
        if repo_slug in failing:
            raise RemoteSnapshotError(f"git clone failed for {repo_slug} (rc=128)")
        return build_local_snapshot(
            FIXTURES / "clean_repo", meta_version, meta_commit, config, slug=repo_slug,
            meta_standards=kw.get("meta_standards"), meta_required_refs=kw.get("meta_required_refs"),
        )
    return build


def test_one_failing_repo_is_reported_and_the_others_still_run(capsys, meta_repo: Path):
    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=_fake_remote({"Beta"})):
        rc = cli.main(["--all", "--gh-token", "x", "--format", "json", *_base(meta_repo)])
    report = json.loads(capsys.readouterr().out)
    by_slug = {r["slug"]: r for r in report["repos"]}
    assert set(by_slug) == {"Alpha", "Beta", "Fresh"}, "live repos all listed"
    [failure] = by_slug["Beta"]["findings"]
    assert failure["check"] == "snapshot" and failure["severity"] == "error"
    assert "remote snapshot failed" in failure["message"]
    assert by_slug["Alpha"]["findings"] == [] and by_slug["Fresh"]["findings"] == []
    assert rc == 1, "a failed repo is drift to report, not a tool error"


def test_every_repo_failing_is_a_tool_error(capsys, meta_repo: Path):
    with patch("scripts.drift_check.cli.build_remote_snapshot",
               side_effect=_fake_remote({"Alpha", "Beta", "Fresh"})):
        rc = cli.main(["--all", "--gh-token", "x", *_base(meta_repo)])
    assert rc == 2
    assert "every remote snapshot failed" in capsys.readouterr().err


def test_json_output_comes_from_the_same_run(tmp_path, capsys, meta_repo: Path):
    out = tmp_path / "findings.json"
    calls = []

    def build(*a, **kw):
        calls.append(kw.get("repo_slug", a[0] if a else None))
        return _fake_remote({"Beta"})(*a, **kw)

    with patch("scripts.drift_check.cli.build_remote_snapshot", side_effect=build):
        rc = cli.main(["--all", "--gh-token", "x", "--format", "markdown",
                       "--json-output", str(out), *_base(meta_repo)])
    assert len(calls) == 3, "each repo is snapshotted once"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["errors"] == 1
    assert "# Drift report" in capsys.readouterr().out
    assert rc == 1


def test_sticky_best_effort_keeps_the_drift_exit_code(capsys, meta_repo: Path):
    def fail(*a, **kw):
        raise RuntimeError("gh failed")

    with patch("scripts.drift_check.cli.issue.upsert_sticky_issue", side_effect=fail):
        rc = cli.main(["--local", str(FIXTURES / "clean_repo"), "--update-sticky-issue",
                       "--sticky-best-effort", "--gh-token", "x", *_base(meta_repo)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "Sticky issue: failed" in captured.out
    assert "warning: sticky-issue upsert failed" in captured.err
