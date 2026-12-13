"""The workflow conventions of .github/workflows/README.md hold for every
workflow the scaffold generates, not only the meta-repo's own: values reach
``run:`` scripts through ``env:``, never through ``${{ }}`` expansion, and the
release workflows accept only a MAJOR.MINOR.PATCH manifest version."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
pytest.importorskip("jinja2")

from scaffold import generator  # noqa: E402

VARIANTS = {
    "cursor-plugin": {"repo_type": "cursor-plugin", "skills": 2, "rules": 1},
    "cursor-plugin-mcp": {"repo_type": "cursor-plugin", "mcp_server": True},
    "mcp-server": {"repo_type": "mcp-server"},
    "deployed-service": {"repo_type": "mcp-server", "deployed_service": True},
}


@pytest.fixture(scope="module")
def repos(tmp_path_factory) -> dict[str, Path]:
    out = {}
    for name, kw in VARIANTS.items():
        dest = tmp_path_factory.mktemp(f"hygiene-{name}")
        out[name] = Path(generator.generate_repo(
            name="Hygiene Probe", description="workflow hygiene test", output=str(dest),
            register=False, verbose=False, **kw,
        ))
    return out


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_rendered_workflows_pass_values_to_run_through_env(repos, variant):
    offenders = []
    for path in sorted((repos[variant] / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (doc.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                if "${{" in (step.get("run") or ""):
                    offenders.append(f"{path.name}:{job_name}: {step.get('name') or step.get('id')}")
    assert not offenders, f"move expressions to env: {offenders}"


def _version_step(repo: Path) -> dict:
    doc = yaml.safe_load((repo / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    steps = next(iter(doc["jobs"].values()))["steps"]
    return next(s for s in steps if s.get("id") == "ver")


def _set_version(repo: Path, variant: str, value: str) -> None:
    rel = "package.json" if variant in ("mcp-server", "deployed-service") else ".cursor-plugin/plugin.json"
    path = repo / rel
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = value
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("variant", sorted(VARIANTS))
@pytest.mark.parametrize("value,ok", [("1.2.3", True), ("1.2", False), ("v1.2.3", False), ("1.2.3 extra", False)])
def test_release_reads_only_a_plain_semver_version(repos, tmp_path, variant, value, ok):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    if variant in ("mcp-server", "deployed-service") and not shutil.which("node"):
        pytest.skip("node needed")
    repo = tmp_path / "repo"
    shutil.copytree(repos[variant], repo)
    _set_version(repo, variant, value)
    out = tmp_path / "out"
    out.write_text("", encoding="utf-8")
    result = subprocess.run(
        [bash, "-c", _version_step(repo)["run"]], cwd=repo,
        env=dict(os.environ, GITHUB_OUTPUT=str(out)), capture_output=True, text=True,
    )
    assert (result.returncode == 0) is ok, result.stdout + result.stderr
    written = out.read_text(encoding="utf-8")
    assert (f"version={value}" in written) is ok
