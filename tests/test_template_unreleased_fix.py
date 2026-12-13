"""#282 (tool repos): the scaffolded release.yml fails when a feat or fix
lands after the tag for the current version, instead of skipping silently.
Renders each release template variant and runs its real step under bash."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import git, git_env

yaml = pytest.importorskip("yaml")
pytest.importorskip("jinja2")

from scaffold import generator  # noqa: E402

STEP = "Fail if a feat or fix landed under the released version"
VARIANTS = {
    "cursor-plugin": {"repo_type": "cursor-plugin"},
    "mcp-server": {"repo_type": "mcp-server"},
    "deployed-service": {"repo_type": "mcp-server", "deployed_service": True},
}


@pytest.fixture(scope="module")
def steps(tmp_path_factory) -> dict[str, dict]:
    out = {}
    for name, kw in VARIANTS.items():
        dest = tmp_path_factory.mktemp(name)
        root = Path(generator.generate_repo(
            name="Guard Probe", description="release guard test", output=str(dest),
            register=False, verbose=False, **kw,
        ))
        workflow = yaml.safe_load((root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
        job = next(iter(workflow["jobs"].values()))
        names = [s.get("name") for s in job["steps"]]
        assert STEP in names, (name, names)
        idx = names.index(STEP)
        assert names[idx - 1] == "Check if tag already exists"
        out[name] = job["steps"][idx]
    return out


def _git(repo: Path, *args: str) -> None:
    git(repo, *args)


def _run(tmp_path: Path, step: dict, after_tag: list[str]) -> tuple[int, str]:
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "fix: a (released)")
    _git(repo, "tag", "v1.4.0")
    for message in after_tag:
        _git(repo, "commit", "-q", "--allow-empty", "-m", message)
    env = git_env(VERSION="1.4.0")
    proc = subprocess.run([bash, "-c", step["run"]], cwd=repo, env=env, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_step_only_runs_when_the_tag_exists_and_reads_version_from_env(steps, variant):
    step = steps[variant]
    assert step["if"] == "steps.check.outputs.skip == 'true'"
    assert step["env"]["VERSION"] == "${{ steps.ver.outputs.version }}"
    assert "${{" not in step["run"]


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_fix_under_released_version_fails(steps, variant, tmp_path):
    code, log = _run(tmp_path, steps[variant], ["fix: b (same bump as a)", "feat(x)!: c"])
    assert code == 1, log
    assert "v1.4.0 is already released" in log and "fix: b" in log and "feat(x)!: c" in log


@pytest.mark.parametrize("messages", [
    [],
    ["docs: typo", "chore(deps): bump x"],
    ["fix: ci only [skip version]"],
    ["fix: body opt-out\n\nworkflow-only change [skip version]"],
], ids=["no-commits", "non-feat-fix", "skip-in-subject", "skip-in-body"])
def test_nothing_unreleased_passes(steps, tmp_path, messages):
    code, log = _run(tmp_path, steps["cursor-plugin"], messages)
    assert code == 0, log
    assert "nothing to release" in log


def test_one_release_template_and_one_copy_of_the_rule():
    """#318: one release template for every repo type, and the unreleased
    feat/fix loop in exactly one scaffold template file."""
    templates = generator.TEMPLATES_DIR
    assert not (templates / "release.mcp.yml.j2").exists()
    holders = sorted(
        p.name for p in templates.rglob("*.j2")
        if "UNRELEASED+=" in p.read_text(encoding="utf-8")
    )
    assert holders == ["_unreleased-check.yml.j2"], holders


@pytest.mark.parametrize("name, kw, manifest, publishes", [
    ("cursor-plugin", {"repo_type": "cursor-plugin"}, "plugin.json", False),
    ("cursor-plugin-mcp", {"repo_type": "cursor-plugin", "mcp_server": True}, "plugin.json", False),
    ("mcp-server", {"repo_type": "mcp-server"}, "package.json", True),
    ("deployed-service", {"repo_type": "mcp-server", "deployed_service": True}, "package.json", False),
])
def test_release_variant_branches_only_on_manifest_and_publish(tmp_path, name, kw, manifest, publishes):
    root = Path(generator.generate_repo(
        name="Variant Probe", description="release variant test", output=str(tmp_path),
        register=False, verbose=False, **kw,
    ))
    text = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    job = next(iter(yaml.safe_load(text)["jobs"].values()))
    assert job["timeout-minutes"] == 5
    names = [s.get("name") for s in job["steps"]]
    assert f"Read version from {manifest}" in names
    assert "Resume a release whose tag exists without a GitHub Release" in names
    assert ("gh workflow run publish.yml" in text) is publishes
    assert text.count("gh workflow run publish.yml") == (2 if publishes else 0)
    for step in job["steps"]:
        assert "${{" not in step.get("run", ""), (name, step.get("name"))
