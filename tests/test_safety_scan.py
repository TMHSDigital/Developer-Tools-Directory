"""#203: the public-repo safety scan blocks common credential files by name
and scans file contents with a pinned, checksum-verified gitleaks."""
from __future__ import annotations

import re

import pytest

from tests.conftest import REPO_ROOT

yaml = pytest.importorskip("yaml")


def _safety_steps() -> dict:
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
    return {s.get("name"): s for s in wf["jobs"]["safety-scan"]["steps"]}


def _name_regex() -> re.Pattern:
    run = _safety_steps()["No committed secrets"]["run"]
    return re.compile(re.search(r"grep -E '([^']+)'", run).group(1))


@pytest.mark.parametrize("path", [
    ".env", "app/.env", ".env.production", "secrets.json", "config/credentials.json",
    "certs/server.pem", "tls.key", "store.p12", "cert.pfx", "tools/.npmrc", ".pypirc",
    "keys/id_rsa", "id_ed25519", "id_ecdsa",
])
def test_credential_file_names_are_blocked(path):
    assert _name_regex().search(path), f"{path} should be blocked"


@pytest.mark.parametrize("path", [
    "src/app.py", "docs/environment.md", "keyboard.md", "id_rsa.pub", "scaffold/templates/gitignore.j2",
])
def test_ordinary_file_names_pass(path):
    assert not _name_regex().search(path), f"{path} should not be blocked"


def test_content_scan_is_pinned_and_verified():
    step = _safety_steps()["No secrets in file contents (gitleaks)"]
    env = step["env"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", str(env["GITLEAKS_VERSION"]))
    assert re.fullmatch(r"[0-9a-f]{64}", env["GITLEAKS_SHA256"])
    run = step["run"]
    assert "sha256sum -c" in run
    assert run.index("sha256sum -c") < run.index('"$RUNNER_TEMP/gitleaks" dir'), "verify before running"
    assert "--redact" in run and "--exit-code 1" in run
