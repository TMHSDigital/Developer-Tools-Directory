"""``--fix-workflows`` (#322): write the scaffold render of missing and
stale workflows into local clones, keeping each repo's version pins."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from scripts.drift_check import cli
from scripts.drift_check.checks.workflow_content import (
    NAME,
    WorkflowContentCheck,
    carry_pins,
    collect_pins,
    normalize,
    render_scaffold_workflows,
    workflow_pragma,
)
from scripts.drift_check.models import RepoConfig, RepoSnapshot
from scripts.drift_check.semver import parse_version
from tests.conftest import REPO_ROOT

WF = Path(".github") / "workflows"


# --- pin carry-over (no scaffold render needed) ----------------------------

RENDER = (
    "name: Drift\n"
    "jobs:\n"
    "  d:\n"
    "    steps:\n"
    "      - uses: actions/checkout@v7\n"
    "      - uses: actions/setup-python@v7\n"
    "      - uses: TMHSDigital/Developer-Tools-Directory/.github/actions/drift-check@v1.21\n"
    "        with:\n"
    "          meta-repo-ref: v1.21\n"
    "      - run: echo new step\n"
)
EXISTING = (
    "# local header\n"
    "name: Drift\n"
    "jobs:\n"
    "  d:\n"
    "    steps:\n"
    "      # - uses: actions/checkout@v1 (commented out, not a pin)\n"
    "      - uses: actions/checkout@v4\n"
    "      - uses: TMHSDigital/Developer-Tools-Directory/.github/actions/drift-check@v1.19\n"
    "        with:\n"
    "          meta-repo-ref: v1.19\n"
)


def test_collect_pins_reads_the_normalized_patterns_and_skips_comments():
    pins = collect_pins(EXISTING)
    assert pins["uses: actions/checkout"] == ["v4"]
    assert pins["/.github/actions/drift-check"] == ["v1.19"]
    assert pins["meta-repo-ref:"] == ["v1.19"]


def test_carry_pins_keeps_repo_pins_and_scaffold_structure():
    text, changed = carry_pins(RENDER, EXISTING)
    assert "actions/checkout@v4" in text
    assert "drift-check@v1.19" in text
    assert "meta-repo-ref: v1.19" in text
    # A pin the repo does not have keeps the scaffold's value.
    assert "actions/setup-python@v7" in text
    assert "echo new step" in text
    assert changed == 3
    # Only pins changed: the structure is the scaffold's.
    assert normalize(text) == normalize(RENDER)


def test_carry_pins_maps_repeated_keys_in_order():
    render = "a:\n  - uses: actions/checkout@v7\nb:\n  - uses: actions/checkout@v7\nc:\n  - uses: actions/checkout@v7\n"
    existing = "a:\n  - uses: actions/checkout@v3\nb:\n  - uses: actions/checkout@v4\n"
    text, _ = carry_pins(render, existing)
    assert re.findall(r"checkout@(v\d+)", text) == ["v3", "v4", "v4"]


def test_workflow_pragma_is_a_full_line_comment():
    assert workflow_pragma("# drift-ignore: workflow-content\nname: X\n") is not None
    p = workflow_pragma('name: X\n  # drift-ignore: workflow-content reason="pinned for Y"\n')
    assert p is not None and p.reason == "pinned for Y"
    assert workflow_pragma("# drift-ignore: version-signal\nname: X\n") is None
    assert workflow_pragma("run: echo '# drift-ignore: workflow-content'\n") is None


def test_check_reports_pragma_skipped_instead_of_a_difference():
    text = "# drift-ignore: workflow-content\nname: Local\n"
    snap = RepoSnapshot(
        slug="p", repo_type="mcp-server", files={}, meta_version=parse_version("1.0.0"),
        meta_commit="sha", config=RepoConfig(slug="p", repo_type="mcp-server"),
        present_workflows=frozenset({"release.yml"}), workflow_texts={"release.yml": text},
    )
    findings = list(WorkflowContentCheck(lambda *_a: {"release.yml": "name: Release\n"}).run(snap))
    assert [(f.check, f.severity, f.code) for f in findings] == [(NAME, "info", "pragma-skipped")]


# --- end to end on a fixture repo -----------------------------------------


@pytest.fixture
def meta_repo(tmp_path: Path) -> Path:
    root = tmp_path / "meta"
    (root / "standards").mkdir(parents=True)
    (root / "STANDARDS_VERSION").write_text("1.6.3", encoding="utf-8")
    (root / "standards" / "required-refs.json").write_text(
        '{"version": 1, "requirements": {"cursor-plugin": {}, "mcp-server": {}}}',
        encoding="utf-8",
    )
    return root


def _config(tmp_path: Path, repo_skips: dict | None = None) -> Path:
    cfg = {
        "version": 1,
        "globals": {"signal_policy": "same-major-minor", "skip_checks": []},
        "types": {
            "cursor-plugin": {
                "skip_checks": [],
                "required_workflows": ["validate.yml", "release.yml", "stale.yml", "drift-check.yml"],
            },
            "mcp-server": {"skip_checks": [], "required_workflows": []},
        },
        "repos": {slug: {"skip_checks": skips} for slug, skips in (repo_skips or {}).items()},
    }
    path = tmp_path / "drift-config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def _plugin_repo(tmp_path: Path, name: str = "fixture-plugin") -> Path:
    """A cursor-plugin whose release.yml is an older, edited copy with its
    own pins, whose drift-check.yml is current, and with validate.yml and
    stale.yml missing."""
    pytest.importorskip("jinja2")
    render = render_scaffold_workflows("cursor-plugin", False, False)
    repo = tmp_path / name
    (repo / ".cursor-plugin").mkdir(parents=True)
    (repo / ".cursor-plugin" / "plugin.json").write_text('{"name": "fixture"}', encoding="utf-8")
    wf = repo / WF
    wf.mkdir(parents=True)
    release = re.sub(r"actions/checkout@v\d+", "actions/checkout@v4", render["release.yml"])
    release = release.rstrip("\n") + "\n      - run: echo an older local step\n"
    (wf / "release.yml").write_text(release, encoding="utf-8")
    drift = re.sub(r"(meta-repo-ref:\s*)v[\d.]+", r"\1v1.5", render["drift-check.yml"])
    drift = re.sub(r"(drift-check)@v[\d.]+", r"\1@v1.5", drift)
    (wf / "drift-check.yml").write_text(drift, encoding="utf-8")
    return repo


def _run(repo: Path, meta_repo: Path, config: Path, *extra: str) -> int:
    return cli.main([
        "--local", str(repo), "--meta-repo", str(meta_repo),
        "--config", str(config), "--fix-workflows", *extra,
    ])


def _snapshot_files(repo: Path) -> dict:
    return {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def test_fix_workflows_writes_missing_and_rewrites_stale_keeping_pins(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    drift_before = (repo / WF / "drift-check.yml").read_bytes()
    render = render_scaffold_workflows("cursor-plugin", False, False)

    rc = _run(repo, meta_repo, _config(tmp_path))
    err = capsys.readouterr().err
    assert rc != 2, err

    # Missing required workflows are written as the scaffold renders them.
    assert (repo / WF / "validate.yml").read_text(encoding="utf-8") == render["validate.yml"]
    assert (repo / WF / "stale.yml").read_text(encoding="utf-8") == render["stale.yml"]
    # The stale one is the scaffold's structure with the repo's pins.
    release = (repo / WF / "release.yml").read_text(encoding="utf-8")
    assert "echo an older local step" not in release
    assert normalize(release) == normalize(render["release.yml"])
    assert "actions/checkout@v4" in release
    assert not re.search(r"actions/checkout@v(?!4\b)\d+", release)
    # A workflow that only differs in pins is not touched.
    assert (repo / WF / "drift-check.yml").read_bytes() == drift_before
    # Files the scaffold renders but the repo does not require are not added.
    assert not (repo / WF / "pages.yml").exists()

    # Per-file summary, and nothing committed.
    assert "fix-workflows: created fixture-plugin: .github/workflows/validate.yml (missing required workflow)" in err
    assert "fix-workflows: created fixture-plugin: .github/workflows/stale.yml" in err
    assert re.search(r"fix-workflows: rewritten fixture-plugin: \.github/workflows/release\.yml \(.*1 pin\(s\) carried", err)
    assert "3 file(s) written" in err and "commit it yourself" in err
    assert not (repo / ".git").exists()

    # A second run finds nothing left to write.
    _run(repo, meta_repo, _config(tmp_path))
    assert "0 file(s) written" in capsys.readouterr().err


def test_fix_workflows_keeps_crlf_line_endings(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    path = repo / WF / "release.yml"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _run(repo, meta_repo, _config(tmp_path))
    data = path.read_bytes()
    assert b"echo an older local step" not in data
    assert data.count(b"\r\n") == data.count(b"\n")


def test_skipped_repo_is_untouched(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    before = _snapshot_files(repo)
    rc = _run(repo, meta_repo, _config(tmp_path, {"fixture-plugin": [NAME]}))
    err = capsys.readouterr().err
    assert rc != 2, err
    assert _snapshot_files(repo) == before
    assert "skipped fixture-plugin (workflow-content is in skip_checks)" in err


def test_required_workflows_skip_leaves_missing_files_alone(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    _run(repo, meta_repo, _config(tmp_path, {"fixture-plugin": ["required-workflows"]}))
    assert not (repo / WF / "validate.yml").exists()
    assert "echo an older local step" not in (repo / WF / "release.yml").read_text(encoding="utf-8")


def test_drift_ignore_pragma_leaves_the_workflow_alone(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    path = repo / WF / "release.yml"
    path.write_text("# drift-ignore: workflow-content\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    before = path.read_bytes()
    _run(repo, meta_repo, _config(tmp_path))
    err = capsys.readouterr().err
    assert path.read_bytes() == before
    assert "skipped fixture-plugin: .github/workflows/release.yml (drift-ignore pragma)" in err


@pytest.mark.parametrize("remote_args", [["--remote", "TMHSDigital/CFX-Developer-Tools"], ["--all"]])
def test_refuses_remote_snapshots(tmp_path, meta_repo, capsys, remote_args):
    repo = _plugin_repo(tmp_path)
    before = _snapshot_files(repo)
    rc = _run(repo, meta_repo, _config(tmp_path), *remote_args)
    assert rc == 2
    assert "--fix-workflows works on --local clones only" in capsys.readouterr().err
    assert _snapshot_files(repo) == before


def test_without_the_flag_nothing_is_written(tmp_path, meta_repo, capsys):
    repo = _plugin_repo(tmp_path)
    before = _snapshot_files(repo)
    cli.main([
        "--local", str(repo), "--meta-repo", str(meta_repo),
        "--config", str(_config(tmp_path)), "--workflow-content",
    ])
    assert _snapshot_files(repo) == before


def test_composite_action_and_ci_never_pass_fix_workflows():
    paths = [REPO_ROOT / ".github" / "actions" / "drift-check" / "action.yml"]
    paths += sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
    paths += sorted((REPO_ROOT / "scaffold" / "templates").glob("*.j2"))
    for path in paths:
        assert "--fix-workflows" not in path.read_text(encoding="utf-8"), path
