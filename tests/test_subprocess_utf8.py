"""#308: gh and node write UTF-8. The scripts that read their output must
decode it as UTF-8, not the locale code page (cp1252 on Windows), or a
non-ASCII About description becomes mojibake in registry.json.

Each test swaps the real command for a Python child process that writes
UTF-8 bytes, so the decoding is the real subprocess path, and also checks
the encoding the script asked for (a UTF-8 locale would hide the bug)."""
from __future__ import annotations

import json
import subprocess
import sys

from scripts import check_docs_site as cds
from scripts import check_fleet_about as cfa
from scripts import register_tool as rt
from tests.test_check_docs_site import _copy

TEXT = "Café tools → über 中文"


def _child(monkeypatch, *, stdout: str = "", stderr: str = "", rc: int = 0) -> list[dict]:
    """Route subprocess.run to a Python child writing ``stdout``/``stderr``
    as UTF-8 bytes; returns the list of kwargs each call was made with."""
    real_run = subprocess.run
    calls: list[dict] = []
    code = (
        "import sys\n"
        f"sys.stdout.buffer.write({stdout.encode('utf-8')!r})\n"
        f"sys.stderr.buffer.write({stderr.encode('utf-8')!r})\n"
        f"sys.exit({rc})\n"
    )

    def run(_cmd, *args, **kwargs):
        calls.append(kwargs)
        return real_run([sys.executable, "-c", code], *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def _about_json(**extra) -> str:
    return json.dumps({
        "description": TEXT,
        "homepageUrl": "https://example.org/",
        "repositoryTopics": [{"name": "sample"}],
        **extra,
    }, ensure_ascii=False)


def test_register_tool_fetch_about_decodes_utf8(monkeypatch):
    calls = _child(monkeypatch, stdout=_about_json(primaryLanguage={"name": "Python"}))
    about = rt.fetch_about("TMHSDigital/X")
    assert about is not None
    assert about["description"] == TEXT
    assert calls[0].get("encoding") == "utf-8"


def test_check_fleet_about_fetch_repo_decodes_utf8(monkeypatch):
    calls = _child(monkeypatch, stdout=_about_json())
    live = cfa.fetch_repo("TMHSDigital/X")
    assert live["description"] == TEXT
    assert calls[0].get("encoding") == "utf-8"


def test_check_fleet_about_error_cause_decodes_utf8(monkeypatch):
    _child(monkeypatch, stderr=f"HTTP 401: {TEXT}\nmore\n", rc=1)
    live = cfa.fetch_repo("TMHSDigital/X")
    assert live == {"error": f"HTTP 401: {TEXT}"}


def test_check_docs_site_node_stderr_decodes_utf8(monkeypatch, tmp_path):
    root = _copy(tmp_path)
    monkeypatch.setattr(cds.shutil, "which", lambda name: "node")
    calls = _child(monkeypatch, stderr=f"SyntaxError: {TEXT}\n", rc=1)
    errors = cds.check(root, require_node=True)
    assert any(f"SyntaxError: {TEXT}" in e for e in errors)
    assert calls and all(c.get("encoding") == "utf-8" for c in calls)
