"""#326, #352: CI tool coverage and pins live where reviewers and Dependabot
can see them."""
from __future__ import annotations

import re

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")
jinja2 = pytest.importorskip("jinja2")

WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_codeql_analyzes_python_workflows_and_javascript():
    job = _load(WORKFLOWS / "codeql.yml")["jobs"]["analyze"]
    languages = job["strategy"]["matrix"]["language"]
    assert set(languages) == {"python", "actions", "javascript-typescript"}
    init = next(s for s in job["steps"] if "codeql-action/init" in s.get("uses", ""))
    assert init["with"]["build-mode"] == "none"
    assert not any("codeql-action/autobuild" in s.get("uses", "") for s in job["steps"])


def test_ruff_is_pinned_in_requirements_and_ci_installs_from_it():
    reqs = (REPO_ROOT / "requirements-test.txt").read_text(encoding="utf-8")
    assert re.search(r"^ruff==\d+\.\d+\.\d+$", reqs, re.MULTILINE)
    validate = (WORKFLOWS / "validate.yml").read_text(encoding="utf-8")
    assert "pip install ruff" not in validate, "install ruff from requirements-test.txt"
    steps = _load(WORKFLOWS / "validate.yml")["jobs"]["test-matrix"]["steps"]
    names = [s.get("name") for s in steps]
    install = names.index("Install test dependencies")
    assert "requirements-test.txt" in steps[install]["run"]
    assert install < names.index("Lint Python (ruff)")


def test_scaffold_pip_dependabot_ignores_mcp_majors():
    template = (REPO_ROOT / "scaffold" / "templates" / "dependabot.yml.j2").read_text(encoding="utf-8")
    rendered = jinja2.Template(template).render(type="cursor-plugin", has_mcp=True)
    pip = next(u for u in yaml.safe_load(rendered)["updates"] if u["package-ecosystem"] == "pip")
    assert {
        "dependency-name": "mcp",
        "update-types": ["version-update:semver-major"],
    } in pip["ignore"]
