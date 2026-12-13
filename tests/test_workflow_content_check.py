"""Opt-in workflow-content check (#207): compares a repo's workflows with
what the scaffold renders today, ignoring comments and version pins."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.drift_check.checks.workflow_content import (
    NAME,
    WorkflowContentCheck,
    normalize,
)
from scripts.drift_check.cli import _run_checks
from scripts.drift_check.semver import parse_version
from scripts.drift_check.snapshot import build_local_snapshot
from scripts.drift_check.models import DriftConfig, RepoConfig, RepoSnapshot
from tests.conftest import REPO_ROOT

META = parse_version("1.20.0")
RELEASE = "name: Release\non:\n  push:\n    branches: [main]\njobs:\n  r:\n    steps:\n      - uses: actions/checkout@v7\n      - run: echo release\n"


def _snap(repo_type="cursor-plugin", texts=None, archetype=None, skip=frozenset()) -> RepoSnapshot:
    texts = texts or {}
    return RepoSnapshot(
        slug="probe",
        repo_type=repo_type,
        files={},
        meta_version=META,
        meta_commit="sha",
        config=RepoConfig(slug="probe", repo_type=repo_type, skip_checks=frozenset(skip)),
        present_workflows=frozenset(texts),
        workflow_texts=texts,
        archetype=archetype,
    )


def _renderer(variants):
    calls = []

    def render(repo_type, has_mcp, deployed):
        calls.append((repo_type, has_mcp, deployed))
        return variants[(repo_type, has_mcp, deployed)]

    render.calls = calls
    return render


def test_normalize_ignores_comments_blank_lines_and_pins():
    a = "# header\nname: X\n\nsteps:\n  - uses: actions/checkout@v7\n  - uses: TMHSDigital/Developer-Tools-Directory/.github/actions/drift-check@v1.20\n    with:\n      meta-repo-ref: v1.20   \n"
    b = "name: X\nsteps:\n  # note\n  - uses: actions/checkout@v9\n  - uses: TMHSDigital/Developer-Tools-Directory/.github/actions/drift-check@v1.21\n    with:\n      meta-repo-ref: v1.21\n"
    assert normalize(a) == normalize(b)


def test_identical_workflow_reports_nothing():
    r = _renderer({("cursor-plugin", False, False): {"release.yml": RELEASE},
                   ("cursor-plugin", True, False): {"release.yml": RELEASE}})
    assert list(WorkflowContentCheck(r).run(_snap(texts={"release.yml": RELEASE}))) == []


def test_changed_workflow_is_reported_as_info_with_first_difference():
    edited = RELEASE.replace("echo release", "echo release && git push origin main")
    r = _renderer({("cursor-plugin", False, False): {"release.yml": RELEASE},
                   ("cursor-plugin", True, False): {"release.yml": RELEASE}})
    findings = list(WorkflowContentCheck(r).run(_snap(texts={"release.yml": edited})))
    assert len(findings) == 1
    f = findings[0]
    assert (f.check, f.severity) == (NAME, "info")
    assert f.file == Path(".github/workflows/release.yml")
    assert "git push origin main" in f.message


def test_cursor_plugin_uses_the_closer_mcp_variant():
    plain = "name: Validate\njobs:\n  a:\n    steps:\n      - run: check json\n"
    with_mcp = plain + "      - run: check mcp.json\n"
    r = _renderer({("cursor-plugin", False, False): {"validate.yml": plain},
                   ("cursor-plugin", True, False): {"validate.yml": with_mcp}})
    assert list(WorkflowContentCheck(r).run(_snap(texts={"validate.yml": with_mcp}))) == []
    assert list(WorkflowContentCheck(r).run(_snap(texts={"validate.yml": plain}))) == []


def test_deployed_service_archetype_selects_its_render():
    r = _renderer({("mcp-server", False, True): {"release.yml": RELEASE}})
    snap = _snap(repo_type="mcp-server", texts={"release.yml": RELEASE}, archetype="deployed-service")
    assert list(WorkflowContentCheck(r).run(snap)) == []
    assert r.calls == [("mcp-server", False, True)]


def test_missing_workflow_is_left_to_required_workflows():
    r = _renderer({("cursor-plugin", False, False): {"release.yml": RELEASE, "stale.yml": "name: Stale\n"},
                   ("cursor-plugin", True, False): {"release.yml": RELEASE, "stale.yml": "name: Stale\n"}})
    assert list(WorkflowContentCheck(r).run(_snap(texts={"release.yml": RELEASE}))) == []


def test_unknown_type_and_skip_checks_are_silent():
    r = _renderer({})
    assert list(WorkflowContentCheck(r).run(_snap(repo_type="unknown"))) == []
    assert list(WorkflowContentCheck(r).run(_snap(skip={NAME}))) == []
    assert r.calls == []


def test_missing_jinja2_reports_one_skip():
    def render(*_args):
        raise ImportError("No module named 'jinja2'")
    findings = list(WorkflowContentCheck(render).run(_snap(texts={"release.yml": RELEASE})))
    assert len(findings) == 1
    assert findings[0].severity == "info" and "skipped" in findings[0].message


def test_scaffold_error_reports_one_skip_instead_of_crashing():
    """#301: a VERSION the generator refuses must not crash drift_check."""
    pytest.importorskip("jinja2")
    sys.path.insert(0, str(REPO_ROOT / "scaffold"))
    import generator  # noqa: E402

    def render(*_args):
        raise generator.ScaffoldError("VERSION contents 'banana' are not a valid semver string")
    findings = list(WorkflowContentCheck(render).run(_snap(texts={"release.yml": RELEASE})))
    assert len(findings) == 1
    assert findings[0].severity == "info" and "skipped" in findings[0].message
    assert "banana" in findings[0].message


def test_check_is_opt_in():
    edited = {"release.yml": "name: Totally different\n"}
    snap = _snap(texts=edited)
    assert not [f for f in _run_checks([snap]) if f.check == NAME]


@pytest.mark.parametrize("args", [
    ["--skills", "1", "--rules", "1"],
    ["--mcp-server"],
    ["--type", "mcp-server"],
    ["--type", "mcp-server", "--deployed-service"],
])
def test_fresh_scaffold_matches_itself(tmp_path, args):
    pytest.importorskip("jinja2")
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scaffold" / "create-tool.py"), "--name", "Wf Self",
         "--description", "t", "--no-register", "--output", str(tmp_path), *args],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    repo = tmp_path / "wf-self"
    snap = build_local_snapshot(repo, META, "sha", DriftConfig(), slug="wf-self")
    assert snap.workflow_texts, "snapshot did not collect workflow texts"
    assert set(snap.workflow_texts) == set(snap.present_workflows)
    findings = list(WorkflowContentCheck().run(snap))
    assert findings == [], [f.message for f in findings]
