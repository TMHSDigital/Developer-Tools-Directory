"""Born-green integration test for the scaffold generator.

Renders a repo of each supported type with ``scaffold/create-tool.py`` and
asserts the Phase-2-B properties against the generated tree:

* ``detect_repo_type`` returns the intended type (not ``unknown``);
* the meta drift checker reports zero error/warn findings (born green);
* every standards-version marker equals the meta ``STANDARDS_VERSION``;
* workflow action pins equal the train derived from the meta ``VERSION``;
* the README aggregate counts match the generated content, so the repo's
  own ``validate-counts`` job would pass on day one;
* the emitted workflow set EXACTLY equals the per-type required set from
  ``standards/drift-checker.config.json`` plus the two optional-for-both
  workflows (``label-sync.yml``, ``pages.yml``) - no more, no less.

The last assertion is the regression guard for the
"mcp-server-got-plugin-workflows" bug class: it fails CI the moment the
renderer emits a workflow that does not belong to a type, instead of the
drift surfacing three reconciles later.

Run directly or with pytest::

    pytest tests/test_scaffold_born_green.py -v
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.drift_check.checks import (  # noqa: E402
    BrokenRefsCheck,
    RequiredRefsCheck,
    RequiredWorkflowsCheck,
    StaleCountsCheck,
    VersionSignalCheck,
)
from scripts.drift_check.checks.required_refs import load_required_refs  # noqa: E402
from scripts.drift_check.config import load_config  # noqa: E402
from scripts.drift_check.semver import parse_version  # noqa: E402
from scripts.fleet_repo import detect_repo_type  # noqa: E402
from scripts.drift_check.snapshot import (  # noqa: E402
    build_local_snapshot,
    list_meta_standards,
)

CREATE_TOOL = REPO_ROOT / "scaffold" / "create-tool.py"
CONFIG_PATH = REPO_ROOT / "standards" / "drift-checker.config.json"
REQUIRED_REFS_PATH = REPO_ROOT / "standards" / "required-refs.json"

OPTIONAL_FOR_BOTH = frozenset({"label-sync.yml", "pages.yml"})

# Workflows a type emits beyond its drift-required set and the
# optional-for-both pair. mcp-server repos emit a build/test CI and an
# auto-release workflow; these are intentionally NOT drift-required (a sibling
# that lacks them must not go red), so they live here rather than in
# drift-checker.config.json.
EMITTED_EXTRA: dict[str, frozenset[str]] = {
    "mcp-server": frozenset({"ci.yml", "release.yml"}),
}

# Each case is a distinct render. ``type`` is the intended repo type, ``args``
# are extra CLI flags, ``detect`` is the type detect_repo_type MUST return.
# The "*-with-skills" / "*-empty" variants are the regression guards:
#   - mcp-server-with-skills was the PR #74 latent fragility: the old detector
#     keyed on directory presence and flipped it to "unknown", silently losing
#     required-workflow enforcement. With positive-marker detection (package.json)
#     it must classify as mcp-server.
#   - cursor-plugin-empty proves born-green tolerates ZERO skill/rule content.
_CASES: dict[str, dict] = {
    "cursor-plugin": {
        "type": "cursor-plugin",
        "args": ["--skills", "2", "--rules", "1"],
        "detect": "cursor-plugin",
    },
    "cursor-plugin-empty": {
        "type": "cursor-plugin",
        "args": [],
        "detect": "cursor-plugin",
    },
    "mcp-server": {
        "type": "mcp-server",
        "args": [],
        "detect": "mcp-server",
    },
    "mcp-server-with-skills": {
        "type": "mcp-server",
        "args": ["--skills", "3", "--rules", "2"],
        "detect": "mcp-server",
    },
    "mcp-server-deployed-service": {
        "type": "mcp-server",
        "args": ["--deployed-service"],
        "detect": "mcp-server",
        "deployed_service": True,
    },
}



def _standards_version() -> str:
    return (REPO_ROOT / "STANDARDS_VERSION").read_text(encoding="utf-8").strip()


def _meta_version_parts() -> tuple[int, int, int]:
    raw = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    # A prerelease or build suffix is allowed; pins use the core (#301).
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", raw)
    assert m, f"VERSION is not semver: {raw!r}"
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def _required_workflows(repo_type: str) -> frozenset[str]:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return frozenset(cfg["types"][repo_type]["required_workflows"])


def _render(label: str, dest: Path) -> Path:
    """Render a case with --no-register (these assertions are about the
    generated tree, not the catalog; registration is covered separately)."""
    case = _CASES[label]
    slug = f"born-green-{label}"
    cmd = [
        sys.executable,
        str(CREATE_TOOL),
        "--name",
        f"Born Green {label}",
        "--description",
        "born green probe",
        "--type",
        case["type"],
        "--slug",
        slug,
        "--output",
        str(dest),
        "--no-register",
        *case["args"],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 0, f"scaffold failed:\n{proc.stdout}\n{proc.stderr}"
    repo = dest / slug
    assert repo.is_dir(), f"expected generated repo at {repo}"
    return repo


@pytest.fixture(scope="module")
def rendered(tmp_path_factory) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for label in _CASES:
        dest = tmp_path_factory.mktemp(label)
        out[label] = _render(label, dest)
    return out


def _run_drift_checks(repo: Path, slug: str):
    meta_version = parse_version(_standards_version())
    cfg = load_config(CONFIG_PATH)
    required_refs = load_required_refs(REQUIRED_REFS_PATH)
    meta_standards = list_meta_standards(REPO_ROOT)
    snap = build_local_snapshot(
        repo_path=repo,
        meta_version=meta_version,
        meta_commit="born-green-test",
        config=cfg,
        slug=slug,
        meta_standards=meta_standards,
        meta_required_refs=dict(required_refs),
    )
    checks = (
        VersionSignalCheck(),
        BrokenRefsCheck(),
        RequiredRefsCheck(),
        RequiredWorkflowsCheck(),
        StaleCountsCheck(),
    )
    findings = []
    for check in checks:
        findings.extend(check.run(snap))
    return snap, findings


@pytest.mark.parametrize("label", list(_CASES))
def test_detected_type_matches(rendered, label):
    repo = rendered[label]
    expected = _CASES[label]["detect"]
    got = detect_repo_type(repo)
    assert got == expected, (
        f"case {label!r} ({_CASES[label]['type']}) detected as {got!r}, "
        f"expected {expected!r}"
    )


@pytest.mark.parametrize("label", list(_CASES))
def test_born_green_no_drift(rendered, label):
    repo = rendered[label]
    repo_type = _CASES[label]["type"]
    snap, findings = _run_drift_checks(repo, f"born-green-{label}")
    assert snap.repo_type == repo_type
    actionable = [f for f in findings if f.severity in ("error", "warn")]
    assert actionable == [], (
        f"freshly scaffolded {label} repo is not born green: "
        + "; ".join(f"{f.check}/{f.severity}: {f.message}" for f in actionable)
    )


@pytest.mark.parametrize("label", list(_CASES))
def test_standards_markers_current(rendered, label):
    repo = rendered[label]
    expected = _standards_version()
    marker_files = [repo / "AGENTS.md", repo / "CLAUDE.md"]
    for skill_md in (repo / "skills").glob("*/SKILL.md"):
        marker_files.append(skill_md)
    for rule_mdc in (repo / "rules").glob("*.mdc"):
        marker_files.append(rule_mdc)
    for f in marker_files:
        text = f.read_text(encoding="utf-8")
        assert f"standards-version: {expected}" in text, (
            f"{f.relative_to(repo)} missing current standards-version {expected}"
        )


@pytest.mark.parametrize("label", list(_CASES))
def test_action_pins_derived(rendered, label):
    repo = rendered[label]
    repo_type = _CASES[label]["type"]
    major, minor, _patch = _meta_version_parts()
    drift = (repo / ".github" / "workflows" / "drift-check.yml").read_text(encoding="utf-8")
    assert f"drift-check@v{major}.{minor}" in drift, (
        f"drift-check.yml not pinned to derived @v{major}.{minor}"
    )
    # drift-check's meta-repo-ref is covered by
    # test_meta_action_code_ref_matches_uses_pin.
    _ = repo_type


# #201: main is protected for everyone, so the release workflow must never
# write to it. The version is bumped in the PR; CI only tags and releases.
@pytest.mark.parametrize("label", list(_CASES))
def test_release_workflow_only_tags(rendered, label):
    yaml = pytest.importorskip("yaml")
    text = (rendered[label] / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    for forbidden in ("git commit", "git push origin main", "git push origin HEAD", "release-doc-sync"):
        assert forbidden not in text, f"release.yml must not {forbidden!r}"
    wf = yaml.safe_load(text)
    steps = [s for job in wf["jobs"].values() for s in job.get("steps") or []]
    runs = "\n".join(s.get("run") or "" for s in steps)
    assert 'git tag "v$v"' in runs and "gh release create" in runs


def _run_validate_version(repo: Path) -> subprocess.CompletedProcess:
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((repo / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
    step = wf["jobs"]["validate-version"]["steps"][-1]
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("bash and python3 are needed to run generated workflow steps")
    return subprocess.run([bash, "-e", "-c", step["run"]], cwd=repo, capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C.UTF-8"})


@pytest.mark.parametrize(
    "path, old, new, message",
    [
        ("README.md", "badge/version-0.1.0-", "badge/version-0.1.1-", "README.md version badge"),
        ("CHANGELOG.md", "## [0.1.0]", "## [0.0.9]", "CHANGELOG.md has no"),
        ("CLAUDE.md", "**Version:** 0.1.0", "**Version:** 0.2.0", "CLAUDE.md **Version:**"),
        ("ROADMAP.md", "**Current:** v0.1.0", "**Current:** v0.2.0", "ROADMAP.md **Current:**"),
    ],
)
def test_validate_version_rejects_a_stale_reference(rendered, tmp_path, path, old, new, message):
    repo = tmp_path / "repo"
    shutil.copytree(rendered["cursor-plugin"], repo)
    target = repo / path
    text = target.read_text(encoding="utf-8")
    assert old in text, f"test assumes {path} quotes {old!r}"
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    proc = _run_validate_version(repo)
    assert proc.returncode != 0 and message in proc.stderr, proc.stderr


def test_validate_version_accepts_a_consistent_bump(rendered, tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(rendered["cursor-plugin"], repo)
    manifest = repo / ".cursor-plugin" / "plugin.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["version"] = "0.2.0"
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for path, old, new in (
        ("README.md", "badge/version-0.1.0-", "badge/version-0.2.0-"),
        ("CHANGELOG.md", "## [0.1.0] - Unreleased", "## [0.2.0] - 2026-12-11\n\n- feature\n\n## [0.1.0] - 2026-12-01"),
        ("CLAUDE.md", "**Version:** 0.1.0", "**Version:** 0.2.0"),
        ("ROADMAP.md", "**Current:** v0.1.0", "**Current:** v0.2.0"),
    ):
        f = repo / path
        f.write_text(f.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
    proc = _run_validate_version(repo)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("label", list(_CASES))
def test_readme_counts_consistent(rendered, label):
    repo = rendered[label]
    repo_type = _CASES[label]["type"]
    skills_dir = repo / "skills"
    rules_dir = repo / "rules"
    skill_count = (
        len([d for d in skills_dir.iterdir() if (d / "SKILL.md").is_file()])
        if skills_dir.is_dir()
        else 0
    )
    rule_count = (
        len([f for f in rules_dir.iterdir() if f.suffix == ".mdc"])
        if rules_dir.is_dir()
        else 0
    )
    readme = (repo / "README.md").read_text(encoding="utf-8")
    if repo_type == "cursor-plugin":
        assert f"{skill_count} skills" in readme, (
            f"README missing '{skill_count} skills' (validate-counts would fail)"
        )
        assert f"{rule_count} rules" in readme, (
            f"README missing '{rule_count} rules' (validate-counts would fail)"
        )


@pytest.mark.parametrize("label", list(_CASES))
def test_emitted_workflow_set_exact(rendered, label):
    repo = rendered[label]
    repo_type = _CASES[label]["type"]
    present = frozenset(
        p.name
        for p in (repo / ".github" / "workflows").iterdir()
        if p.suffix in (".yml", ".yaml")
    )
    expected = (
        _required_workflows(repo_type)
        | OPTIONAL_FOR_BOTH
        | EMITTED_EXTRA.get(repo_type, frozenset())
    )
    if _CASES[label].get("deployed_service"):
        expected = expected - {"publish.yml"}
    assert present == expected, (
        f"{label} emitted workflows {sorted(present)} != expected "
        f"{sorted(expected)} (required for {repo_type} union optional-for-both)"
    )


def test_deployed_service_shape(rendered):
    """Deployed-service mcp-servers omit publish/npm and declare the archetype."""
    repo = rendered["mcp-server-deployed-service"]
    assert not (repo / ".github" / "workflows" / "publish.yml").exists()
    assert (repo / ".github" / "workflows" / "release.yml").is_file()
    manifest = json.loads((repo / ".drift-check.json").read_text(encoding="utf-8"))
    assert manifest == {"archetype": "deployed-service"}
    pkg = json.loads((repo / "package.json").read_text(encoding="utf-8"))
    assert pkg.get("private") is True
    assert not str(pkg.get("name", "")).startswith("@tmhs/")
    readme = (repo / "README.md").read_text(encoding="utf-8")
    assert f"npm install {repo.name}" not in readme
    assert "not an npm package" in readme
    release = (repo / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "gh workflow run publish.yml" not in release

    library = rendered["mcp-server"]
    assert (library / ".github" / "workflows" / "publish.yml").is_file()
    assert not (library / ".drift-check.json").exists()
    lib_pkg = json.loads((library / "package.json").read_text(encoding="utf-8"))
    assert lib_pkg["name"].startswith("@tmhs/")
    assert "gh workflow run publish.yml" in (
        library / ".github" / "workflows" / "release.yml"
    ).read_text(encoding="utf-8")
    dep = (library / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert 'dependency-name: "vitest"' in dep
    assert "version-update:semver-major" in dep


def _make_temp_registry_root(tmp_path: Path) -> Path:
    """Copy the catalog artifacts sync_all touches into a temp root so
    registration can be exercised without mutating the live registry."""
    root = tmp_path / "catalog"
    (root / "docs").mkdir(parents=True)
    for rel in ("registry.json", "README.md", "CLAUDE.md", "VERSION"):
        shutil.copy2(REPO_ROOT / rel, root / rel)
    shutil.copy2(REPO_ROOT / "docs" / "index.html", root / "docs" / "index.html")
    shutil.copy2(REPO_ROOT / "docs" / "search-index.json", root / "docs" / "search-index.json")
    shutil.copytree(REPO_ROOT / "standards", root / "standards")
    return root


@pytest.mark.parametrize("label", ["cursor-plugin", "mcp-server-with-skills", "mcp-server-deployed-service"])
def test_registration_round_trips(tmp_path, label):
    """Generation-with-registration must produce a schema-valid registry
    entry and leave the catalog sync-clean (sync --check passes), so a repo
    cannot be born unregistered or born inconsistent. Exercised against a
    TEMP registry root - the live registry.json is never touched."""
    from scripts.sync_from_registry import sync_all  # noqa: E402

    case = _CASES[label]
    root = _make_temp_registry_root(tmp_path)
    slug = f"reg-{label}"
    cmd = [
        sys.executable,
        str(CREATE_TOOL),
        "--name",
        f"Reg {label}",
        "--description",
        "registration round-trip probe",
        "--type",
        case["type"],
        "--slug",
        slug,
        "--output",
        str(tmp_path / "out"),
        "--registry-root",
        str(root),
        *case["args"],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 0, f"register failed:\n{proc.stdout}\n{proc.stderr}"

    entries = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    matches = [e for e in entries if e["slug"] == slug]
    assert len(matches) == 1, f"{slug} not registered exactly once"
    entry = matches[0]

    # #156: the real validator, not a hand-copied schema.
    from scripts.validate_registry import validate  # noqa: E402

    assert validate(entries) == [], validate(entries)
    assert entry["status"] == "experimental", "a fresh, unreleased repo is experimental"
    assert "version" not in entry, "registry entry must not carry a version field"
    assert entry["type"] == case["detect"], (
        f"registered type {entry['type']!r} != detected {case['detect']!r}"
    )
    if case["type"] == "mcp-server":
        if case.get("deployed_service"):
            assert entry.get("archetype") == "deployed-service"
            assert "npm" not in entry
        else:
            assert entry.get("npm", "").startswith("@tmhs/")
            assert "archetype" not in entry

    drift = sync_all(root, check=True)
    assert drift is False, "catalog is not sync-clean after registration"


# #150: a tool repo's pin must cover the code the composite action runs, not
# only its action.yml. Every generated use of a meta composite action passes
# meta-repo-ref equal to its own @ref, and pages.yml pins the site template.
_META_ACTION = "TMHSDigital/Developer-Tools-Directory/.github/actions/"


def _all_steps(repo: Path):
    yaml = pytest.importorskip("yaml")
    for wf in sorted((repo / ".github" / "workflows").glob("*.yml")):
        data = yaml.safe_load(wf.read_text(encoding="utf-8"))
        for job in (data.get("jobs") or {}).values():
            for step in job.get("steps") or []:
                yield wf.name, step


@pytest.mark.parametrize("label", list(_CASES))
def test_meta_action_code_ref_matches_uses_pin(rendered, label):
    seen = 0
    for wf, step in _all_steps(rendered[label]):
        uses = step.get("uses") or ""
        if not uses.startswith(_META_ACTION):
            continue
        seen += 1
        pin = uses.rsplit("@", 1)[1]
        assert re.fullmatch(r"v\d+\.\d+", pin), f"{wf}: {uses} is not a vMAJOR.MINOR pin"
        assert (step.get("with") or {}).get("meta-repo-ref") == pin, (
            f"{wf}: meta-repo-ref must equal the uses: pin {pin}"
        )
    assert seen, "no meta composite action used"


@pytest.mark.parametrize("label", [lbl for lbl, c in _CASES.items() if c["type"] == "cursor-plugin"])
def test_pages_pins_site_template_and_requirements(rendered, label):
    steps = [s for wf, s in _all_steps(rendered[label]) if wf == "pages.yml"]
    template = next(s for s in steps if (s.get("with") or {}).get("sparse-checkout") == "site-template")
    assert re.fullmatch(r"v\d+\.\d+", template["with"].get("ref", "")), "site-template checkout not pinned"
    assert template["with"].get("persist-credentials") is False
    runs = " ".join(s.get("run") or "" for s in steps)
    assert "pip install -r _template/site-template/requirements.txt" in runs
    assert "pip install Jinja2" not in runs


# #202: dependency code never runs in the job that can mint an OIDC token.
_LIBRARY_LABELS = [
    lbl for lbl, c in _CASES.items() if c["type"] == "mcp-server" and not c.get("deployed_service")
]


@pytest.mark.parametrize("label", _LIBRARY_LABELS)
def test_publish_isolates_id_token_from_dependency_code(rendered, label):
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load(
        (rendered[label] / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    )
    assert not wf.get("permissions"), "publish.yml must grant permissions per job, not at the top"
    token_jobs = []
    for name, job in wf["jobs"].items():
        runs = "\n".join(s.get("run") or "" for s in job.get("steps") or [])
        if (job.get("permissions") or {}).get("id-token") == "write":
            token_jobs.append(name)
            for banned in ("npm ci", "npm run", "npm test", "npm pack"):
                assert banned not in runs, f"{name} has id-token and runs {banned!r}"
            installs = [ln.strip() for ln in runs.splitlines() if "npm install" in ln]
            assert all("-g --ignore-scripts npm@^" in ln for ln in installs), installs
            assert "npm publish" in runs and "--ignore-scripts" in runs
        else:
            if "npm ci" in runs:
                assert "npm ci --ignore-scripts" in runs
                assert "package-lock.json is missing" in runs, "build must require a lockfile"
                assert "npm install;" not in runs and "else npm install" not in runs
    assert token_jobs == ["publish"], f"exactly one job may hold id-token: {token_jobs}"
    assert "npm@latest" not in (rendered[label] / ".github" / "workflows" / "publish.yml").read_text(
        encoding="utf-8"
    )


# #206: generated content follows the standards it is born under.
@pytest.mark.parametrize("label", [lbl for lbl, c in _CASES.items() if c["type"] == "cursor-plugin"])
def test_plugin_output_follows_rules_manifest_and_readme_standards(rendered, label):
    repo = rendered[label]
    slug = repo.name
    for rule in (repo / "rules").glob("*.mdc") if (repo / "rules").is_dir() else []:
        assert rule.name.startswith(f"{slug}-"), f"{rule.name}: rules.md requires <tool-slug>-<topic>.mdc"
        assert '"**/*"' not in rule.read_text(encoding="utf-8"), f"{rule.name}: rules.md forbids **/* globs"
    validate = (repo / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
    assert "'keywords'" in validate, "plugin-manifest.md lists keywords as required"
    readme = (repo / "README.md").read_text(encoding="utf-8")
    for section in ("## How It Works", "## Quick Start", "## Features"):
        assert section in readme, f"readme-template.md requires {section!r}"
    assert readme.index("## How It Works") < readme.index("## Quick Start") < readme.index("## Features")


# #209: a fence glued onto a line (Jinja trim_blocks eating a newline) leaves
# the rest of the document rendered as code.
@pytest.mark.parametrize("label", list(_CASES))
def test_generated_markdown_fences_are_balanced(rendered, label):
    repo = rendered[label]
    bad = []
    for md in sorted(repo.rglob("*.md")):
        lines = md.read_text(encoding="utf-8").splitlines()
        fences = [ln for ln in lines if ln.lstrip().startswith("```")]
        glued = [ln for ln in lines if "```" in ln and not ln.lstrip().startswith("```")]
        if len(fences) % 2 or glued:
            bad.append(f"{md.relative_to(repo)}: {len(fences)} fences, glued={glued[:1]}")
    assert not bad, "unbalanced code fences:\n" + "\n".join(bad)


# Born green means the generated repo's own CI passes on first push, not only
# the drift checker. Run every shell step of the generated validate.yml
# against the render (#205: the empty plugin failed its skill check).
_PLUGIN_LABELS = [label for label, case in _CASES.items() if case["type"] == "cursor-plugin"]


@pytest.mark.parametrize("label", _PLUGIN_LABELS)
def test_generated_validate_workflow_passes_on_render(rendered, label):
    yaml = pytest.importorskip("yaml")
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("bash and python3 are needed to run generated workflow steps")
    repo = rendered[label]
    wf = yaml.safe_load((repo / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    ran = 0
    for job_name, job in wf["jobs"].items():
        if job.get("if") == "github.event_name == 'pull_request'":
            continue  # PR-only (needs PR refs); covered by test_scaffold_workflow_audit
        for step in job.get("steps") or []:
            script = step.get("run")
            if not script:
                continue
            proc = subprocess.run([bash, "-e", "-c", script], cwd=repo, env=env,
                                  capture_output=True, text=True)
            ran += 1
            assert proc.returncode == 0, (
                f"{label}: {job_name} / {step.get('name')} failed (rc={proc.returncode}):\n"
                f"{proc.stdout}\n{proc.stderr}"
            )
    assert ran, "no shell steps found in the generated validate.yml"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


@pytest.mark.parametrize("label", sorted(_CASES))
def test_label_sync_matches_the_hardened_meta_workflow(rendered, label):
    """#187: the generated label-sync skips fork PRs, holds its permissions
    at job level, keeps ${{ }} out of run:, and creates labels only when
    missing (no --force recoloring)."""
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load((rendered[label] / ".github" / "workflows" / "label-sync.yml").read_text(encoding="utf-8"))
    assert doc["permissions"] == {}
    job = doc["jobs"]["label"]
    assert job["if"] == "github.event.pull_request.head.repo.full_name == github.repository"
    assert job["permissions"] == {"contents": "read", "pull-requests": "write"}
    for step in job["steps"]:
        run = step.get("run", "")
        assert "${{" not in run, step.get("name")
        assert "--force" not in run
    assert 'grep -qx "$label"' in job["steps"][-1]["run"]


# #192: these assertions used to be ~25 shell greps in validate.yml's
# "Validate scaffold" job against one rendered plugin. As pytest cases they
# run for every plugin render and gate merges through "Run drift_check tests".
PLUGIN_CASES = sorted(k for k, v in _CASES.items() if v["type"] == "cursor-plugin")


def _text(repo: Path, rel: str) -> str:
    return (repo / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("label", PLUGIN_CASES)
def test_plugin_workflow_regressions(rendered, label):
    repo = rendered[label]
    major, minor, _patch = _meta_version_parts()
    validate = _text(repo, ".github/workflows/validate.yml")
    drift = _text(repo, ".github/workflows/drift-check.yml")
    release = _text(repo, ".github/workflows/release.yml")
    assert "validate-counts" in validate
    assert "validate-version" in validate
    # The meta action pin and the checker ref are derived from VERSION (#150).
    assert f"drift-check@v{major}.{minor}" in drift
    assert re.search(rf"^\s*meta-repo-ref: v{major}\.{minor}$", drift, re.MULTILINE)
    # The version is bumped in the PR; CI only tags (#201).
    assert "git commit" not in release and "git push origin main" not in release
    assert 'tag -f "v$major"' in release
    dependabot = _text(repo, ".github/dependabot.yml")
    assert 'package-ecosystem: "github-actions"' in dependabot


@pytest.mark.parametrize("label", PLUGIN_CASES)
def test_plugin_doc_regressions(rendered, label):
    import datetime

    repo = rendered[label]
    assert re.search(r"^\*\*Version:\*\* 0\.1\.0", _text(repo, "CLAUDE.md"), re.MULTILINE)
    roadmap = _text(repo, "ROADMAP.md")
    assert "<!-- standards-version:" in roadmap
    assert re.search(r"^\*\*Current:\*\* v0\.1\.0", roadmap, re.MULTILINE)
    assert "<!-- standards-version:" in _text(repo, "AGENTS.md")
    license_text = _text(repo, "LICENSE")
    # The year is derived at generation time (UTC), like the scaffold does.
    year = datetime.datetime.now(datetime.timezone.utc).year
    assert f"Copyright (c) {year} TM Hospitality Strategies" in license_text
    assert "SPDX-License-Identifier: CC-BY-NC-ND-4.0" in license_text
    contributing = _text(repo, "CONTRIBUTING.md")
    assert "Developer Certificate of Origin" in contributing and "Signed-off-by" in contributing
