"""#195: the opt-in placeholders check flags scaffold TODOs left in shipped
repos, and its markers match what the scaffold writes today."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from scripts.drift_check import cli
from tests.conftest import REPO_ROOT

pytest.importorskip("jinja2")


def _scaffold(tmp_path):
    subprocess.run(
        [sys.executable, str(REPO_ROOT / "scaffold" / "create-tool.py"), "--name", "Placeholder Probe",
         "--description", "x", "--skills", "1", "--rules", "1", "--no-register", "--output", str(tmp_path)],
        check=True, capture_output=True,
    )
    return tmp_path / "placeholder-probe"


def _run(repo, *flags):
    out = repo.parent / "findings.json"
    code = cli.main(["--local", str(repo), "--format", "json", "--json-output", str(out),
                     "--fail-on", "error", "--verbose", *flags])
    report = json.loads(out.read_text(encoding="utf-8"))
    return code, [f for r in report["repos"] for f in r["findings"]]


def test_fresh_scaffold_trips_every_marker_only_when_opted_in(tmp_path):
    repo = _scaffold(tmp_path)
    _code, findings = _run(repo)
    assert not [f for f in findings if f["check"] == "placeholders"], "opt-in: off by default (born-green)"
    _code, findings = _run(repo, "--placeholders")
    mine = [f for f in findings if f["check"] == "placeholders"]
    warns = [f for f in mine if f["severity"] == "warn"]
    infos = [f for f in mine if f["severity"] == "info"]
    # One placeholder description per skill and per rule; three body markers.
    assert len(warns) == 2 and len(infos) == 3, mine
    assert any("SKILL.md" in f["file"] for f in warns) and any(f["file"].endswith(".mdc") for f in warns)


def test_filled_in_repo_is_clean_and_plain_todos_are_ignored(tmp_path):
    repo = _scaffold(tmp_path)
    for path in list((repo / "skills").rglob("SKILL.md")) + list((repo / "rules").glob("*.mdc")):
        text = path.read_text(encoding="utf-8")
        for marker in ("TODO - describe this skill", "TODO - describe this rule"):
            text = text.replace(marker, "Use when working on probes.")
        text = "\n".join(ln for ln in text.splitlines() if "TODO:" not in ln) + "\nTODO: our own note\n"
        path.write_text(text, encoding="utf-8")
    _code, findings = _run(repo, "--placeholders")
    assert not [f for f in findings if f["check"] == "placeholders"]
