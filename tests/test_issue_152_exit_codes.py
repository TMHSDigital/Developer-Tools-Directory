"""Regression tests for issue #152: tool errors must exit 2.

The release-doc-sync composite action treats rc=0 and rc=1 as success and
only fails on rc>=2. A bad argument that exits 1 is therefore reported as a
green step with no files changed. These tests pin the documented exit-code
contract in both release_doc_sync and drift_check.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.drift_check import cli
from scripts.release_doc_sync.sync import main
from tests.conftest import FIXTURES, REPO_ROOT

SYNC_SCRIPT = REPO_ROOT / "scripts" / "release_doc_sync" / "sync.py"


def _args(repo: Path, **overrides: str) -> list[str]:
    values = {
        "repo-path": str(repo),
        "plugin-version": "1.2.1",
        "previous-version": "1.0.0",
        "repository": "TMHSDigital/Docker-Developer-Tools",
    }
    values.update(overrides)
    args: list[str] = []
    for key, value in values.items():
        args.extend((f"--{key}", value))
    return args


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"plugin-version": "v1.2.1"}, "--plugin-version must be MAJOR.MINOR.PATCH"),
        ({"previous-version": ""}, "--previous-version must be MAJOR.MINOR.PATCH"),
        ({"repository": "no-slash"}, "--repository must be owner/name"),
        ({"date": "25-04-2026"}, "--date must be YYYY-MM-DD"),
        ({"date": "2026-02-30"}, "--date must be YYYY-MM-DD"),
    ],
)
def test_bad_argument_exits_2(
    tmp_path: Path, capsys, overrides: dict[str, str], message: str
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(_args(tmp_path, **overrides))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "::error::" in err
    assert message in err


def test_missing_repo_path_exits_2(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "no-such-dir"
    with pytest.raises(SystemExit) as exc:
        main(_args(missing))
    assert exc.value.code == 2
    assert "--repo-path does not exist" in capsys.readouterr().err


def test_bad_argument_subprocess_exit_code_is_2(tmp_path: Path) -> None:
    """The action reads the process exit code, not the in-process return."""
    proc = subprocess.run(
        [
            sys.executable,
            str(SYNC_SCRIPT),
            *_args(tmp_path, **{"plugin-version": "v1.2.1"}),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "::error::" in proc.stderr


def test_non_utf8_doc_exits_2(tmp_path: Path, capsys) -> None:
    (tmp_path / "CHANGELOG.md").write_bytes(b"\xff\xfe not valid utf-8\n")
    rc = main(_args(tmp_path))
    assert rc == 2
    assert "::error::" in capsys.readouterr().err


def test_malformed_standards_version_exits_2(tmp_path: Path, capsys) -> None:
    meta = tmp_path / "meta"
    meta.mkdir()
    (meta / "STANDARDS_VERSION").write_text("not-a-semver", encoding="utf-8")
    rc = cli.main(
        [
            "--local",
            str(FIXTURES / "clean_repo"),
            "--meta-repo",
            str(meta),
            "--config",
            "nonexistent.json",
        ]
    )
    assert rc == 2
    assert "not a valid semver" in capsys.readouterr().err
