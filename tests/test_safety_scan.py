"""#203: the public-repo safety scan blocks common credential files by name
and scans file contents with a pinned, checksum-verified gitleaks."""
from __future__ import annotations

import os
import re
import shutil
import subprocess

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


def _path_scan_regexes():
    run = _safety_steps()["No local filesystem paths"]["run"]
    patterns = re.findall(r"grep -nE '([^']+)'", run)
    assert len(patterns) == 2, run
    return [re.compile(p) for p in patterns], run


@pytest.mark.parametrize("line", [
    'DEFAULT = Path(r"E:\\.Workspace\\phase1")',  # path-scan: allow (test sample)
    "    --local C:\\Users\\dev\\repo",  # path-scan: allow (test sample)
    "cwd: /home/alice/project/",  # path-scan: allow (test sample)
    "see /Users/bob/code/x",  # path-scan: allow (test sample)
])
def test_path_scan_catches_local_paths(line):
    regexes, _ = _path_scan_regexes()
    assert any(r.search(line) for r in regexes), line


def test_path_scan_covers_code_workflows_and_templates():
    _, run = _path_scan_regexes()
    for glob in ("'*.md'", "'*.py'", "'*.yml'", "'*.j2'"):
        assert glob in run
    assert "git ls-files" in run, "scan tracked files only"
    assert "path-scan: allow" in run


def _bash():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash needed")
    return bash


def _git(repo, *args, email="t@users.noreply.github.com"):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", f"user.email={email}", "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _email_pattern() -> str:
    run = _safety_steps()["No business email leak"]["run"]
    return re.search(r'git grep -nIE "([^"]+)"', run).group(1)


def test_email_scan_covers_every_tracked_text_file():
    """#342: no fixed extension list; workflows, .txt, .cjs and .toml count."""
    run = _safety_steps()["No business email leak"]["run"]
    assert "git grep" in run and "--include" not in run


@pytest.mark.parametrize("rel", [".github/workflows/x.yml", "notes.txt", "tests/a.cjs", "pyproject.toml", ".cursorrules"])
def test_email_scan_flags_address_in_any_file_type(tmp_path, rel):
    bash = _bash()
    # Build the literal from the workflow's own character-class pattern so the
    # address never appears in this file.
    sample = re.sub(r"\[(\w)\]", r"\1", _email_pattern())
    _git(tmp_path, "init", "-q")
    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"contact: someone@{sample}.invalid\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    run = _safety_steps()["No business email leak"]["run"]
    proc = subprocess.run([bash, "-c", run], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_email_scan_passes_clean_tree(tmp_path):
    bash = _bash()
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.yml").write_text("x: 1\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    run = _safety_steps()["No business email leak"]["run"]
    proc = subprocess.run([bash, "-c", run], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _metadata_step():
    return _safety_steps()["No personal addresses in commit metadata"]


def _run_metadata(tmp_path, commits):
    """commits: list of (author_email, committer_email, message)."""
    bash = _bash()
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "base").write_text("0", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    for i, (author, committer, message) in enumerate(commits):
        (repo / f"f{i}").write_text(str(i), encoding="utf-8")
        _git(repo, "add", "-A")
        env = {**os.environ, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": author,
               "GIT_COMMITTER_NAME": "c", "GIT_COMMITTER_EMAIL": committer}
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", message],
                       cwd=repo, env=env, check=True, capture_output=True, text=True)
    head = _git(repo, "rev-parse", "HEAD")
    env = {**os.environ, "BASE_SHA": base, "HEAD_SHA": head}
    return subprocess.run([bash, "-c", _metadata_step()["run"]], cwd=repo, env=env, capture_output=True, text=True)


def test_metadata_check_is_pr_only_with_full_history():
    assert _metadata_step()["if"] == "github.event_name == 'pull_request'"
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))
    checkout = wf["jobs"]["safety-scan"]["steps"][0]
    assert checkout["with"]["fetch-depth"] == 0


def test_metadata_check_passes_noreply_and_github_bots(tmp_path):
    noreply = "123+someone@users.noreply.github.com"
    dependabot = "49699333+dependabot[bot]@users.noreply.github.com"
    actions_bot = "41898282+github-actions[bot]@users.noreply.github.com"
    proc = _run_metadata(tmp_path, [
        (noreply, noreply, f"fix: a\n\nSigned-off-by: someone <{noreply}>\nCo-Authored-By: X <x@example.invalid>"),
        (dependabot, "noreply@github.com", "chore(deps): bump\n\nSigned-off-by: dependabot[bot] <support@github.com>"),
        (noreply, actions_bot, f"chore: sync\n\nSigned-off-by: github-actions[bot] <{actions_bot}>"),
    ])
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("author,committer,message,field", [
    ("dev@example.invalid", "t@users.noreply.github.com", "fix: a", "author"),
    ("t@users.noreply.github.com", "dev@example.invalid", "fix: a", "committer"),
    ("t@users.noreply.github.com", "t@users.noreply.github.com",
     "fix: a\n\nSigned-off-by: Dev <dev@example.invalid>", "sign-off"),
    ("t@users.noreply.github.com", "t@users.noreply.github.com",
     "fix: a\n\nSigned-off-by: Dev <dev@users.noreply.github.com.example.invalid>", "sign-off"),
])
def test_metadata_check_flags_other_addresses(tmp_path, author, committer, message, field):
    proc = _run_metadata(tmp_path, [(author, committer, message)])
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"the {field} address" in proc.stdout
    assert "example.invalid" not in proc.stdout, "do not echo the address into the public log"
