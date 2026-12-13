"""Scaffolded workflow fixes from the full audit, each run against a real
render: release resume (#302), PR-time version-bump gate (#303), job
timeouts (#324), publish builds the tag (#327), bounded README counts
(#337), and OIDC-only publish auth (#347). Shell steps run under bash with
``gh`` replaced by a shell function, so nothing touches the network."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")
pytest.importorskip("jinja2")

sys.path.insert(0, str(REPO_ROOT / "scaffold"))
import generator  # noqa: E402

VARIANTS = {
    "cursor-plugin": {"repo_type": "cursor-plugin", "skills": 2, "rules": 1},
    "cursor-plugin-mcp": {"repo_type": "cursor-plugin", "mcp_server": True},
    "mcp-server": {"repo_type": "mcp-server"},
    "deployed-service": {"repo_type": "mcp-server", "deployed_service": True},
}
RESUME = "Resume a release whose tag exists without a GitHub Release"
BUMP_STEP = "Verify a version bump accompanies feat/fix changes"


@pytest.fixture(scope="module")
def repos(tmp_path_factory) -> dict[str, Path]:
    out = {}
    for name, kw in VARIANTS.items():
        dest = tmp_path_factory.mktemp(name)
        out[name] = Path(generator.generate_repo(
            name="Audit Probe", description="workflow audit test", output=str(dest),
            register=False, verbose=False, **kw,
        ))
    return out


def _wf(repo: Path, name: str) -> dict:
    return yaml.safe_load((repo / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def _step(job: dict, name: str) -> dict:
    return next(s for s in job["steps"] if s.get("name") == name)


def _bash() -> str:
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    return bash


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


# --- #324 -----------------------------------------------------------------

@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_every_generated_job_has_a_timeout(repos, variant):
    missing = []
    for path in sorted((repos[variant] / ".github" / "workflows").glob("*.yml")):
        for job_name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items():
            minutes = job.get("timeout-minutes")
            if not isinstance(minutes, int) or not 0 < minutes <= 30:
                missing.append(f"{path.name}:{job_name}")
    assert not missing, f"jobs without a sane timeout-minutes: {missing}"


# --- #302 -----------------------------------------------------------------

GH_EXISTS = 'gh() { echo "gh $*" >> "$GH_LOG"; return 0; }\n'
GH_MISSING = (
    'gh() { echo "gh $*" >> "$GH_LOG";'
    ' if [ "$1" = api ]; then echo "gh: Not Found (HTTP 404)" >&2; return 1; fi; return 0; }\n'
)
GH_BROKEN = 'gh() { echo "gh $*" >> "$GH_LOG"; echo "gh: Server Error (HTTP 502)" >&2; return 1; }\n'


def _resume(repos: dict, variant: str, tmp_path: Path, gh: str) -> tuple[int, str, str, Path]:
    job = next(iter(_wf(repos[variant], "release.yml")["jobs"].values()))
    step = _step(job, RESUME)
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "chore: release 1.4.0")
    _git(repo, "tag", "v1.4.0")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "docs: after the tag")
    _git(repo, "remote", "add", "origin", str(remote))
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    env = {**os.environ, "VERSION": "1.4.0", "GITHUB_REPOSITORY": "o/r", "GH_LOG": str(log)}
    proc = subprocess.run([_bash(), "-c", gh + step["run"]], cwd=repo, env=env, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr, log.read_text(encoding="utf-8"), remote


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_resume_step_follows_the_tag_check_and_reads_version_from_env(repos, variant):
    job = next(iter(_wf(repos[variant], "release.yml")["jobs"].values()))
    names = [s.get("name") for s in job["steps"]]
    assert RESUME in names
    assert names.index(RESUME) > names.index("Check if tag already exists")
    step = _step(job, RESUME)
    assert "steps.check.outputs.skip == 'true'" in step["if"]
    assert step["env"]["VERSION"] == "${{ steps.ver.outputs.version }}"
    assert "${{" not in step["run"]


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_existing_release_is_not_touched(repos, variant, tmp_path):
    code, out, calls, _ = _resume(repos, variant, tmp_path, GH_EXISTS)
    assert code == 0, out
    assert "nothing to resume" in out
    assert "release create" not in calls and "workflow run" not in calls


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_tag_without_release_is_resumed_without_retagging(repos, variant, tmp_path):
    code, out, calls, remote = _resume(repos, variant, tmp_path, GH_MISSING)
    assert code == 0, out
    assert "gh release create v1.4.0 --title v1.4.0 --generate-notes --verify-tag" in calls
    tagged = _git(tmp_path / "repo", "rev-parse", "v1.4.0^{commit}")
    for floating in ("v1", "v1.4"):
        assert _git(remote, "rev-parse", f"{floating}^{{commit}}") == tagged
    dispatched = "gh workflow run publish.yml --ref v1.4.0" in calls
    assert dispatched == (variant == "mcp-server"), calls


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_other_lookup_errors_fail(repos, variant, tmp_path):
    code, out, calls, _ = _resume(repos, variant, tmp_path, GH_BROKEN)
    assert code == 1, out
    assert "HTTP 502" in out
    assert "release create" not in calls


# --- #327 / #347 -------------------------------------------------------------

def test_release_dispatches_publish_on_the_tag(repos):
    text = (repos["mcp-server"] / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "--ref main" not in text
    assert 'gh workflow run publish.yml --ref "v$v"' in text


@pytest.mark.parametrize("ref,ok", [
    ("refs/tags/v1.4.0", True),
    ("refs/heads/main", False),
    ("refs/tags/v1.3.0", False),
])
def test_publish_refuses_anything_but_the_version_tag(repos, tmp_path, ref, ok):
    if not shutil.which("jq"):
        pytest.skip("jq needed")
    job = _wf(repos["mcp-server"], "publish.yml")["jobs"]["build"]
    names = [s.get("name") for s in job["steps"]]
    guard = "Require the release tag for this version"
    assert names.index(guard) < names.index("Pack the release tarball")
    (tmp_path / "package.json").write_text(json.dumps({"version": "1.4.0"}), encoding="utf-8")
    env = {**os.environ, "GITHUB_REF": ref}
    proc = subprocess.run([_bash(), "-c", _step(job, guard)["run"]], cwd=tmp_path, env=env,
                          capture_output=True, text=True)
    assert (proc.returncode == 0) is ok, proc.stdout + proc.stderr


def test_publish_reads_no_npm_token_and_docs_say_so(repos):
    repo = repos["mcp-server"]
    text = (repo / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    assert "secrets.NPM_TOKEN" not in text and "NODE_AUTH_TOKEN" not in text
    agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert "reads no `NPM_TOKEN` secret" in agents
    assert "first publish once by hand" in agents


# --- #303 -----------------------------------------------------------------

_MANIFEST = {
    "cursor-plugin": ("validate.yml", ".cursor-plugin/plugin.json"),
    "cursor-plugin-mcp": ("validate.yml", ".cursor-plugin/plugin.json"),
    "mcp-server": ("ci.yml", "package.json"),
    "deployed-service": ("ci.yml", "package.json"),
}


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_version_bump_check_is_a_pr_only_job(repos, variant):
    wf_name, manifest = _MANIFEST[variant]
    wf = _wf(repos[variant], wf_name)
    assert "edited" in wf[True]["pull_request"]["types"]  # PyYAML reads `on:` as True
    job = wf["jobs"]["version-bump-check"]
    assert job["if"] == "github.event_name == 'pull_request'"
    step = _step(job, BUMP_STEP)
    assert step["env"]["MANIFEST"] == manifest
    assert "${{" not in step["run"]


def _bump_check(repos, tmp_path, *, commits, bump=False, title="chore: x", variant="cursor-plugin"):
    wf_name, manifest = _MANIFEST[variant]
    script = _step(_wf(repos[variant], wf_name)["jobs"]["version-bump-check"], BUMP_STEP)["run"]
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    target = repo / manifest
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"name": "x", "version": "1.0.0"}), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "chore: base")
    base = _git(repo, "rev-parse", "HEAD")
    for i, message in enumerate(commits):
        (repo / f"f{i}").write_text(str(i), encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", message)
    if bump:
        target.write_text(json.dumps({"name": "x", "version": "1.0.1"}), encoding="utf-8")
        _git(repo, "commit", "-q", "-am", "chore: bump")
    head = _git(repo, "rev-parse", "HEAD")
    env = {**os.environ, "BASE_SHA": base, "HEAD_SHA": head, "PR_TITLE": title, "MANIFEST": manifest}
    return subprocess.run([_bash(), "-c", script], cwd=repo, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("variant", ["cursor-plugin", "mcp-server"])
def test_fix_without_a_bump_fails(repos, tmp_path, variant):
    proc = _bump_check(repos, tmp_path, commits=["fix: a"], variant=variant)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "require a version bump" in proc.stdout + proc.stderr


@pytest.mark.parametrize("variant", ["cursor-plugin", "mcp-server"])
def test_fix_with_a_bump_passes(repos, tmp_path, variant):
    proc = _bump_check(repos, tmp_path, commits=["fix: a"], bump=True, variant=variant)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "1.0.0 -> 1.0.1" in proc.stdout


@pytest.mark.parametrize("kwargs", [
    {"commits": ["docs: a", "chore: b"]},
    {"commits": ["fix: ci only [skip version]"]},
    {"commits": ["fix: a\n\nworkflow-only [skip version]"]},
], ids=["no-feat-fix", "skip-subject", "skip-body"])
def test_no_bump_needed_passes(repos, tmp_path, kwargs):
    proc = _bump_check(repos, tmp_path, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_feat_pr_title_needs_a_bump(repos, tmp_path):
    proc = _bump_check(repos, tmp_path, commits=["chore: a"], title="feat(x): new thing")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    proc2 = _bump_check(repos, tmp_path / "b", commits=["chore: a"], title="feat: x [skip version]")
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr


# --- #337 -----------------------------------------------------------------

@pytest.mark.parametrize("readme,ok", [
    ("2 skills, 1 rules", True),
    ("12 skills - 11 rules", False),
    ("2 skills - 11 rules", False),
    ("**2 skills** and **1 rules**", True),
])
def test_readme_counts_are_bounded(repos, tmp_path, readme, ok):
    if not shutil.which("python3"):
        pytest.skip("python3 needed")
    src = repos["cursor-plugin"]
    repo = tmp_path / "repo"
    shutil.copytree(src / "skills", repo / "skills")
    shutil.copytree(src / "rules", repo / "rules")
    (repo / "README.md").write_text(readme + "\n", encoding="utf-8")
    job = _wf(src, "validate.yml")["jobs"]["validate-counts"]
    script = _step(job, "Check content counts match README")["run"]
    proc = subprocess.run([_bash(), "-e", "-c", script], cwd=repo, capture_output=True, text=True)
    assert (proc.returncode == 0) is ok, proc.stdout + proc.stderr
