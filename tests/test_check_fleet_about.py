"""Tests for scripts/check_fleet_about.py (report-only About drift)."""
from __future__ import annotations

import json
import shlex
import subprocess

from scripts import check_fleet_about as cfa
from scripts import fleet_repo

ENTRY = {
    "repo": "TMHSDigital/Sample",
    "description": "Sample tools",
    "homepage": "https://tmhsdigital.github.io/Sample/",
    "topics": ["sample", "mcp"],
    "skills": 30,
    "rules": 9,
    "mcpTools": 26,
    "status": "active",
}


def _live(**kw):
    base = {
        "description": "Sample tools",
        "homepage": "https://tmhsdigital.github.io/Sample/",
        "topics": ["mcp", "sample"],
    }
    base.update(kw)
    return base


def test_matching_repo_reports_nothing():
    assert cfa.compare(ENTRY, _live()) == []


def test_stale_counts_in_description_are_flagged():
    diffs = cfa.compare(ENTRY, _live(description="Steam tools - 30 AI skills, 9 rules, 25 MCP tools"))
    assert len(diffs) == 1
    assert "25 MCP tools" in diffs[0] and "mcpTools=26" in diffs[0]


def test_empty_fields_and_missing_topics_are_flagged():
    diffs = cfa.compare(ENTRY, _live(description="", topics=[]))
    assert "GitHub description is empty" in diffs
    assert "GitHub topics are empty" in diffs
    diffs = cfa.compare(ENTRY, _live(topics=["sample"]))
    assert any("mcp" in d for d in diffs)


def test_wording_differences_only_with_flag():
    live = _live(description="A richer description of sample tools")
    assert cfa.compare(ENTRY, live) == []
    assert any("description differs" in d for d in cfa.compare(ENTRY, live, wording=True))


def test_unreadable_repo_and_archived_skip():
    report = cfa.check([ENTRY, {**ENTRY, "repo": "TMHSDigital/Old", "status": "archived"}], fetch=lambda repo: None)
    assert list(report) == ["TMHSDigital/Sample"]
    assert "could not read" in report["TMHSDigital/Sample"][0]


def _gh_fails(monkeypatch, stderr="HTTP 401: Bad credentials (https://api.github.com/graphql)\n"):
    def run(cmd, *args, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=stderr + "second line\n")
    monkeypatch.setattr(fleet_repo.subprocess, "run", run)


def _registry(tmp_path, entries):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def test_gh_failure_cause_is_reported(monkeypatch, capsys):
    """#328: gh's stderr is carried into the report, not dropped."""
    _gh_fails(monkeypatch)
    report = cfa.check([ENTRY])
    assert report == {"TMHSDigital/Sample": [f"{cfa.UNREADABLE}: HTTP 401: Bad credentials (https://api.github.com/graphql)"]}
    assert "HTTP 401" in capsys.readouterr().err


def test_every_fetch_failing_exits_2(monkeypatch, tmp_path, capsys):
    """#328: a bad token is a tool failure, not every repo drifting."""
    _gh_fails(monkeypatch)
    rc = cfa.main(["--registry", str(_registry(tmp_path, [ENTRY, {**ENTRY, "repo": "TMHSDigital/Two"}]))])
    out, err = capsys.readouterr()
    assert rc == 2
    assert err.splitlines()[-1].startswith("error: could not read any repository")
    assert "HTTP 401" in err
    assert "differ" not in out


def test_some_fetches_failing_is_still_a_report(monkeypatch):
    fetch = {"TMHSDigital/Sample": {"error": "HTTP 404"}, "TMHSDigital/Two": _live()}
    entries = [ENTRY, {**ENTRY, "repo": "TMHSDigital/Two"}]
    report = cfa.check(entries, fetch=fetch.get)
    assert not cfa.all_unreadable(entries, report)
    assert cfa.all_unreadable(entries[:1], report)


def test_fix_command_covers_each_drifted_field():
    """#362: one gh repo edit per drifted repo, quoted for the shell."""
    live = _live(description="Sample - 25 MCP tools", homepage="", topics=["sample"])
    entry = {**ENTRY, "description": "Sample tools, it's \"quoted\" $HOME"}
    cmd = cfa.fix_command(entry, live)
    argv = shlex.split(cmd)
    assert argv[:4] == ["gh", "repo", "edit", "TMHSDigital/Sample"]
    assert argv[argv.index("--description") + 1] == entry["description"]
    assert argv[argv.index("--homepage") + 1] == ENTRY["homepage"]
    assert argv[argv.index("--add-topic") + 1] == "mcp"
    assert argv.count("--add-topic") == 1


def test_fix_command_only_touches_drifted_fields():
    assert cfa.fix_command(ENTRY, _live()) == ""
    assert cfa.fix_command(ENTRY, None) == ""
    assert cfa.fix_command(ENTRY, {"error": "x"}) == ""
    assert shlex.split(cfa.fix_command(ENTRY, _live(topics=["sample"])))[4:] == ["--add-topic", "mcp"]
    wordy = _live(description="A richer description")
    assert cfa.fix_command(ENTRY, wordy) == ""
    assert "--description" in cfa.fix_command(ENTRY, wordy, wording=True)


def test_commands_flag_prints_commands(monkeypatch, tmp_path, capsys):
    live = {"TMHSDigital/Sample": _live(topics=["sample"]), "TMHSDigital/Two": _live()}
    monkeypatch.setattr(cfa, "fetch_repo", live.get)
    registry = _registry(tmp_path, [ENTRY, {**ENTRY, "repo": "TMHSDigital/Two"}])

    assert cfa.main(["--registry", str(registry), "--commands"]) == 0
    out = capsys.readouterr().out
    assert "gh repo edit TMHSDigital/Sample --add-topic mcp" in out.splitlines()
    assert "TMHSDigital/Two" not in out

    assert cfa.main(["--registry", str(registry), "--commands", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["commands"] == {"TMHSDigital/Sample": "gh repo edit TMHSDigital/Sample --add-topic mcp"}

    assert cfa.main(["--registry", str(registry)]) == 0
    assert "gh repo edit" not in capsys.readouterr().out
