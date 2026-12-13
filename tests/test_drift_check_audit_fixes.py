"""Regression tests for the drift-check audit fixes: exit codes (#300),
failure reporting (#305), clone timeouts (#307), encodings (#308), table
cells (#334), placeholders guards (#336), YAML pragmas (#338), the sticky
issues token (#339), finding codes (#359) and annotations (#363)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.drift_check import cli, snapshot
from scripts.drift_check.checks import PlaceholdersCheck
from scripts.drift_check.config import load_config
from scripts.drift_check.models import FileSnapshot, Finding, RepoConfig, RepoSnapshot
from scripts.drift_check.pragma import extract_pragmas
from scripts.drift_check.report import annotations, gh_summary, issue, markdown
from scripts.drift_check.semver import parse_version
from tests.conftest import FIXTURES

META = parse_version("1.6.3")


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
        json.dumps([{"repo": "TMHSDigital/Alpha", "status": "active"},
                    {"repo": "TMHSDigital/Beta", "status": "active"}]),
        encoding="utf-8",
    )
    return root


def _base(meta_repo: Path) -> list[str]:
    return ["--meta-repo", str(meta_repo), "--config", "nonexistent.json"]


def _empty_snapshot(repo_slug, **kw):
    return RepoSnapshot(
        slug=repo_slug, repo_type="cursor-plugin", files={},
        meta_version=kw["meta_version"], meta_commit=kw["meta_commit"],
        config=RepoConfig(slug=repo_slug, repo_type="cursor-plugin"),
    )


# ------------------------------- #300 ---------------------------------------

def test_malformed_standards_version_is_a_tool_error(capsys, meta_repo: Path):
    (meta_repo / "STANDARDS_VERSION").write_text("not-a-version", encoding="utf-8")
    rc = cli.main(["--local", str(FIXTURES / "clean_repo"), *_base(meta_repo)])
    assert rc == 2
    assert "STANDARDS_VERSION is not a valid semver" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["{not json", '{"repo": "x"}', "[1, 2]"])
def test_malformed_registry_is_a_tool_error(capsys, meta_repo: Path, content):
    (meta_repo / "registry.json").write_text(content, encoding="utf-8")
    rc = cli.main(["--all", "--gh-token", "x", *_base(meta_repo)])
    assert rc == 2
    assert "error: cannot read the repo list" in capsys.readouterr().err


def test_unexpected_crash_is_a_tool_error_not_drift(capsys, meta_repo: Path):
    with patch.object(cli, "_run_checks", side_effect=KeyError("boom")):
        rc = cli.main(["--local", str(FIXTURES / "clean_repo"), *_base(meta_repo)])
    assert rc == 2
    assert "error: drift checker crashed" in capsys.readouterr().err


# ------------------------------- #305 ---------------------------------------

def test_every_clone_failing_still_writes_summary_and_json(tmp_path, meta_repo: Path, monkeypatch):
    summary = tmp_path / "summary.md"
    findings_json = tmp_path / "findings.json"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def fail(repo_slug, **kw):
        raise snapshot.RemoteSnapshotError(f"git clone failed for {repo_slug}\nfatal: line two")

    with patch.object(cli, "build_remote_snapshot", side_effect=fail):
        rc = cli.main(["--all", "--gh-token", "x", "--format", "gh-summary",
                       "--json-output", str(findings_json), *_base(meta_repo)])
    assert rc == 2
    text = summary.read_text(encoding="utf-8")
    assert "Drift check could not run" in text
    assert "git clone failed for Alpha fatal: line two" in text, "cause kept, on one row"
    assert "git clone failed for Beta" in text
    data = json.loads(findings_json.read_text(encoding="utf-8"))
    assert data["summary"]["errors"] == 2
    assert {f["code"] for r in data["repos"] for f in r["findings"]} == {"snapshot-failed"}


# ------------------------------- #307 ---------------------------------------

class _TimeoutThenOk:
    def __init__(self):
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((tuple(args), kwargs))
        raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))


def test_timed_out_clone_is_not_retried_anonymously(tmp_path: Path):
    fake = _TimeoutThenOk()
    sparse_dir = tmp_path / "sparse"
    sparse_dir.mkdir()
    with patch("scripts.drift_check.snapshot.subprocess.run", fake), \
         patch("scripts.drift_check.snapshot.tempfile.mkdtemp", return_value=str(sparse_dir)):
        with pytest.raises(snapshot.RemoteSnapshotTimeout) as exc_info:
            snapshot.build_remote_snapshot(repo_slug="x", meta_version=META, meta_commit="sha",
                                           config=load_config(Path("nope.json")), gh_token="ghp_tok")
    assert len(fake.calls) == 1, "a timeout must not trigger the anonymous retry"
    assert "timed out" in str(exc_info.value)
    assert fake.calls[0][1]["timeout"] == snapshot.GIT_TIMEOUT_SECONDS <= 120


def test_snapshot_deadline_records_remaining_repos_and_keeps_the_report(capsys, meta_repo: Path):
    clock = iter([0.0, 0.0, 1000.0, 1000.0])
    seen = []

    def build(repo_slug, **kw):
        seen.append(repo_slug)
        return _empty_snapshot(repo_slug, **kw)

    with patch.object(cli, "build_remote_snapshot", side_effect=build), \
         patch.object(cli.time, "monotonic", side_effect=lambda: next(clock)):
        rc = cli.main(["--all", "--gh-token", "x", "--format", "json",
                       "--snapshot-deadline", "60", *_base(meta_repo)])
    assert seen == ["Alpha"], "Beta starts after the deadline and is not cloned"
    report = json.loads(capsys.readouterr().out)
    beta = next(r for r in report["repos"] if r["slug"] == "Beta")
    [finding] = beta["findings"]
    assert finding["code"] == "snapshot-deadline" and finding["severity"] == "error"
    assert rc == 1


# ------------------------------- #308 ---------------------------------------

UTF8_TEXT = "café → 日本"


def _python_child(script: str):
    """Wrap subprocess.run so the named program is replaced by a real Python
    child that writes UTF-8 bytes, keeping every keyword argument the code
    under test passes (encoding, errors, input, ...)."""
    real_run = subprocess.run

    def run(args, **kwargs):
        return real_run([sys.executable, "-c", script], **kwargs)
    return run


def test_git_stderr_is_decoded_as_utf8(monkeypatch):
    script = f"import sys; sys.stderr.buffer.write({UTF8_TEXT!r}.encode('utf-8')); sys.exit(1)"
    monkeypatch.setattr(snapshot.subprocess, "run", _python_child(script))
    with pytest.raises(snapshot.RemoteSnapshotError) as exc_info:
        snapshot._run_git(["clone", "x"])
    assert UTF8_TEXT in str(exc_info.value)


def test_gh_runner_round_trips_utf8(monkeypatch):
    script = (
        "import sys; data = sys.stdin.buffer.read(); "
        "sys.stdout.buffer.write(data)"
    )
    monkeypatch.setattr(issue.subprocess, "run", _python_child(script))
    rc, out, _err = issue.make_gh_runner("tok")(["issue", "create"], stdin=UTF8_TEXT)
    assert rc == 0 and out == UTF8_TEXT


def test_fix_stderr_is_decoded_as_utf8(tmp_path, monkeypatch, capsys):
    script = f"import sys; sys.stderr.buffer.write({UTF8_TEXT!r}.encode('utf-8')); sys.exit(1)"
    monkeypatch.setattr(cli.subprocess, "run", _python_child(script))
    repo = tmp_path / "repo"
    (repo / "skills" / "s").mkdir(parents=True)
    (repo / "skills" / "s" / "SKILL.md").write_text("---\nname: s\n---\n", encoding="utf-8")
    finding = Finding(repo="repo", file=Path("skills/s/SKILL.md"), check="version-signal",
                      severity="error", message="missing")
    snap = RepoSnapshot(slug="repo", repo_type="cursor-plugin", files={}, meta_version=META,
                        meta_commit="sha", config=RepoConfig(slug="repo", repo_type="cursor-plugin"))
    assert cli._apply_fixes_live([snap], [repo], [finding], cli.DEFAULT_PHASE1_SCRIPTS, META) == 0
    assert UTF8_TEXT in capsys.readouterr().err


# ------------------------------- #334 ---------------------------------------

def _snap(slug="r", files=None, skip=()):
    return RepoSnapshot(slug=slug, repo_type="cursor-plugin", files=files or {}, meta_version=META,
                        meta_commit="sha",
                        config=RepoConfig(slug=slug, repo_type="cursor-plugin", skip_checks=frozenset(skip)))


def test_multiline_message_stays_in_one_table_row():
    finding = Finding(repo="r", file=None, check="snapshot", severity="error",
                      message="clone failed (rc=128):\nfatal: a | b\n  hint: retry")
    for text in (markdown.render([_snap()], [finding]), gh_summary.render([_snap()], [finding])):
        rows = [ln for ln in text.splitlines() if "clone failed" in ln]
        assert len(rows) == 1
        assert "clone failed (rc=128): fatal: a \\| b hint: retry" in rows[0]
        assert not any(ln.lstrip().startswith(("fatal", "hint")) for ln in text.splitlines())


# ------------------------------- #336 ---------------------------------------

def _placeholder_file(pragma_line: str = "") -> FileSnapshot:
    content = f"---\nname: s\ndescription: TODO - describe this skill\n{pragma_line}---\n".encode()
    path = Path("skills/s/SKILL.md")
    return FileSnapshot(path=path, content=content, signal=None, pragmas=extract_pragmas(path, content))


def test_placeholders_honors_skip_checks():
    snap = _snap(files={Path("skills/s/SKILL.md"): _placeholder_file()}, skip=("placeholders",))
    assert list(PlaceholdersCheck().run(snap)) == []


def test_placeholders_honors_the_drift_ignore_pragma():
    snap = _snap(files={Path("skills/s/SKILL.md"): _placeholder_file("drift-ignore: [placeholders]\n")})
    findings = list(PlaceholdersCheck().run(snap))
    assert [(f.severity, f.code) for f in findings] == [("info", "pragma-skipped")]


def test_placeholders_still_warns_without_an_opt_out():
    snap = _snap(files={Path("skills/s/SKILL.md"): _placeholder_file()})
    assert [f.severity for f in PlaceholdersCheck().run(snap)] == ["warn"]


# ------------------------------- #338 ---------------------------------------

SKILL = Path("skills/x/SKILL.md")


def _names(content: bytes):
    return [p.check_name for p in extract_pragmas(SKILL, content)]


def test_yaml_block_list_pragma():
    content = b"---\nname: x\ndrift-ignore:\n  - version-signal\n  - required-refs\n---\nbody\n"
    assert _names(content) == ["version-signal", "required-refs"]


@pytest.mark.parametrize("content", [
    b"---\ndrift-ignore: [version-signal]  # tracks 1.5\n---\n",
    b"---\ndrift-ignore: version-signal # tracks 1.5\n---\n",
    b"---\ndrift-ignore:  # list below\n  - version-signal  # why\n---\n",
    b"---\ndrift-ignore:\n  - check: version-signal  # why\n---\n",
])
def test_yaml_pragma_with_trailing_comment(content):
    assert _names(content) == ["version-signal"]


def test_hash_inside_a_quoted_reason_is_kept():
    content = b'---\ndrift-ignore:\n  - check: version-signal\n    reason: "issue #12"\n---\n'
    [pragma] = extract_pragmas(SKILL, content)
    assert pragma.reason == "issue #12"


# ------------------------------- #339 ---------------------------------------

def test_issues_token_alone_updates_the_sticky_issue(capsys, meta_repo: Path, monkeypatch):
    for var in ("DRIFT_CHECK_TOKEN", "GITHUB_TOKEN", "DRIFT_CHECK_ISSUES_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    seen = {}

    def fake_upsert(snapshots, findings, meta_commit, **kw):
        seen["token"] = kw.get("gh_token")
        return ("updated", "https://example.invalid/1")

    with patch.object(cli.issue, "upsert_sticky_issue", side_effect=fake_upsert):
        rc = cli.main(["--local", str(FIXTURES / "clean_repo"), "--update-sticky-issue",
                       "--issues-token", "issues-only", *_base(meta_repo)])
    assert rc == 0
    assert seen["token"] == "issues-only"
    assert "Sticky issue: updated" in capsys.readouterr().out


# ------------------------------- #359 ---------------------------------------

def test_json_report_carries_the_sticky_result(tmp_path, meta_repo: Path):
    out = tmp_path / "findings.json"
    with patch.object(cli.issue, "upsert_sticky_issue", side_effect=RuntimeError("HTTP 502")):
        rc = cli.main(["--local", str(FIXTURES / "clean_repo"), "--update-sticky-issue",
                       "--sticky-best-effort", "--gh-token", "x", "--json-output", str(out),
                       *_base(meta_repo)])
    assert rc == 0
    sticky = json.loads(out.read_text(encoding="utf-8"))["sticky_issue"]
    assert sticky == {"action": "failed", "url": None, "error": "HTTP 502"}


def test_json_report_has_no_sticky_key_when_not_requested(tmp_path, meta_repo: Path):
    out = tmp_path / "findings.json"
    cli.main(["--local", str(FIXTURES / "clean_repo"), "--json-output", str(out), *_base(meta_repo)])
    assert "sticky_issue" not in json.loads(out.read_text(encoding="utf-8"))


# ------------------------------- #363 ---------------------------------------

def test_annotation_escaping():
    finding = Finding(repo="r,1", file=Path("skills/a:b/SKILL.md"), check="version-signal",
                      severity="error", message="50% off\nsecond line\r", suggested_fix=None)
    line = annotations.render([finding], local_roots={"r,1": Path("/w/repo")}, workspace="/w").strip()
    assert line.startswith("::error file=repo/skills/a%3Ab/SKILL.md,title=")
    assert "title=drift-check version-signal (r%2C1)::" in line
    assert line.endswith("::50%25 off%0Asecond line%0D")
    assert "\n" not in line


def test_annotations_skip_info_and_map_levels():
    findings = [
        Finding(repo="r", file=None, check="c", severity="info", message="i"),
        Finding(repo="r", file=None, check="c", severity="warn", message="w"),
        Finding(repo="r", file=Path("x.md"), check="c", severity="error", message="e", suggested_fix="do it"),
    ]
    lines = annotations.render(findings).splitlines()
    assert lines[0].startswith("::warning title=") and lines[0].endswith("::w")
    # No workspace mapping: the path goes into the message instead of file=.
    assert lines[1].startswith("::error title=") and lines[1].endswith("::x.md: e (fix: do it)")
    assert len(lines) == 2


def test_cli_prints_annotations_for_a_local_repo(tmp_path, capsys, meta_repo: Path, monkeypatch):
    repo = tmp_path / "ws" / "tool"
    (repo / "skills" / "s").mkdir(parents=True)
    (repo / "skills" / "s" / "SKILL.md").write_text("---\nname: s\n---\nbody\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path / "ws"))
    cli.main(["--local", str(repo), "--gh-annotations", "--format", "json",
              "--output", str(tmp_path / "r.json"), *_base(meta_repo)])
    out = capsys.readouterr().out
    assert "::error file=tool/skills/s/SKILL.md,title=drift-check version-signal (tool)::" in out
