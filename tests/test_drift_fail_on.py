"""#188: warnings (stale-counts deliberately over-warns) do not fail a
mode=self drift check by default; the meta fleet run still fails on them."""
from __future__ import annotations

import json

import pytest

from scripts.drift_check import cli
from scripts.drift_check.models import Finding
from tests.test_drift_check_sticky_scope import _run_step


def _f(sev):
    return Finding(repo="o/r", file="README.md", check="stale-counts", severity=sev, message="m")


@pytest.mark.parametrize("findings,fail_on,code", [
    ([], "warn", 0),
    ([_f("info")], "warn", 0),
    ([_f("warn")], "warn", 1),
    ([_f("warn")], "error", 0),
    ([_f("warn"), _f("error")], "error", 1),
])
def test_exit_code_honours_fail_on(findings, fail_on, code):
    assert cli._exit_code(findings, fail_on) == code


def test_cli_default_is_unchanged():
    assert cli._exit_code([_f("warn")]) == 1


def _fail_on(calls):
    args = json.loads(calls[0])
    return args[args.index("--fail-on") + 1]


@pytest.mark.parametrize("mode,given,expected", [
    ("self", "", "error"),
    ("all", "", "warn"),
    ("self", "warn", "warn"),
    ("all", "error", "error"),
])
def test_action_resolves_fail_on(tmp_path, mode, given, expected):
    proc, calls, _ = _run_step("run", tmp_path, INPUT_MODE=mode, INPUT_FAIL_ON=given,
                               INPUT_UPDATE_STICKY="false")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _fail_on(calls) == expected


def test_action_rejects_a_bad_fail_on(tmp_path):
    proc, calls, _ = _run_step("run", tmp_path, INPUT_FAIL_ON="info")
    assert proc.returncode == 2 and calls == []
