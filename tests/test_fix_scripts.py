"""Tests for the --fix helpers (add_frontmatter.py, add_comment_marker.py)
and the drift-check path that invokes them."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from scripts.drift_check import cli
from scripts.drift_check.semver import parse_version
from scripts.drift_check.models import Finding, RepoConfig, RepoSnapshot

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fm = _load("add_frontmatter")
cm = _load("add_comment_marker")


# ------------------------------- frontmatter --------------------------------


def test_frontmatter_replaces_existing_value():
    text = "---\nname: x\nstandards-version: 1.0.0\n---\nbody\n"
    assert fm.write_signal(Path("SKILL.md"), text, "1.10.1") == "---\nname: x\nstandards-version: 1.10.1\n---\nbody\n"


def test_frontmatter_inserts_key_into_existing_block():
    text = "---\nname: x\n---\nbody\n"
    assert fm.write_signal(Path("SKILL.md"), text, "1.10.1") == "---\nstandards-version: 1.10.1\nname: x\n---\nbody\n"


def test_frontmatter_prepends_block_when_absent():
    text = "# Title\n"
    assert fm.write_signal(Path("SKILL.md"), text, "1.10.1") == "---\nstandards-version: 1.10.1\n---\n# Title\n"


def test_frontmatter_ignores_key_outside_block():
    text = "---\nname: x\n---\nstandards-version: 0.0.1\n"
    out = fm.write_signal(Path("SKILL.md"), text, "2.0.0")
    assert out.startswith("---\nstandards-version: 2.0.0\nname: x\n---\n")
    assert out.endswith("standards-version: 0.0.1\n")


def test_frontmatter_main_writes_file(tmp_path: Path):
    path = tmp_path / "SKILL.md"
    path.write_text("---\nname: x\n---\n", encoding="utf-8")
    assert fm.main(["add_frontmatter.py", str(path), "1.2.3"]) == 0
    assert "standards-version: 1.2.3" in path.read_text(encoding="utf-8")


# ------------------------------- comment marker -----------------------------


def test_marker_replaces_existing():
    text = "<!-- standards-version: 1.0.0 -->\n# Agents\n"
    assert cm.write_signal(Path("AGENTS.md"), text, "1.10.1") == "<!-- standards-version: 1.10.1 -->\n# Agents\n"


def test_marker_inserted_when_missing():
    assert cm.write_signal(Path("AGENTS.md"), "# Agents\n", "1.10.1") == "<!-- standards-version: 1.10.1 -->\n# Agents\n"


def test_marker_main_on_missing_file_fails(tmp_path: Path):
    assert cm.main(["add_comment_marker.py", str(tmp_path / "nope.md"), "1.0.0"]) == 1


# ------------------------------- --fix wiring -------------------------------


def test_apply_fixes_live_inserts_missing_signal(tmp_path: Path):
    repo = tmp_path / "repo"
    (repo / "skills" / "a").mkdir(parents=True)
    skill = repo / "skills" / "a" / "SKILL.md"
    skill.write_text("---\nname: a\n---\nbody\n", encoding="utf-8")
    agents = repo / "AGENTS.md"
    agents.write_text("# Agents\n", encoding="utf-8")

    meta = parse_version("1.10.1")
    snap = RepoSnapshot(
        slug="repo",
        repo_type="cursor-plugin",
        files={},
        meta_version=meta,
        meta_commit="sha",
        config=RepoConfig(slug="repo", repo_type="cursor-plugin"),
    )
    findings = [
        Finding(repo="repo", file=Path("skills/a/SKILL.md"), check="version-signal",
                severity="error", message="missing standards-version"),
        Finding(repo="repo", file=Path("AGENTS.md"), check="version-signal",
                severity="error", message="missing standards-version"),
    ]
    touched = cli._apply_fixes_live([snap], [repo], findings, SCRIPTS_DIR, meta)
    assert touched == 2
    assert "standards-version: 1.10.1" in skill.read_text(encoding="utf-8")
    assert agents.read_text(encoding="utf-8").startswith("<!-- standards-version: 1.10.1 -->")


def test_fix_uses_in_repo_scripts_by_default(tmp_path, capsys):
    """#154: --fix must work from a clean checkout without --fix-scripts;
    the default points at the stampers in this repo's scripts/ dir."""
    import shutil

    assert cli.DEFAULT_PHASE1_SCRIPTS == SCRIPTS_DIR
    assert (cli.DEFAULT_PHASE1_SCRIPTS / "add_frontmatter.py").is_file()
    assert (cli.DEFAULT_PHASE1_SCRIPTS / "add_comment_marker.py").is_file()

    repo = tmp_path / "drifted_repo"
    shutil.copytree(REPO_ROOT / "tests" / "fixtures" / "drift_check" / "drifted_repo", repo)
    skill = repo / "skills" / "majorminor" / "SKILL.md"
    assert "standards-version: 1.5.0" in skill.read_text(encoding="utf-8")

    rc = cli.main(["--local", str(repo), "--fix"])

    current = (REPO_ROOT / "STANDARDS_VERSION").read_text(encoding="utf-8").strip()
    assert rc != 2, capsys.readouterr().err
    assert f"standards-version: {current}" in skill.read_text(encoding="utf-8")


# ------------------------- #155: stamper == checker -------------------------

import pytest  # noqa: E402

from scripts.drift_check.pragma import extract_pragmas  # noqa: E402
from scripts.drift_check.signals import detect_signal, write_signal  # noqa: E402

BOM = "﻿"


@pytest.mark.parametrize("name, text", [
    ("CLAUDE.md", BOM + "# Title\nbody\n"),
    ("AGENTS.md", "# T\r\nx\r\n"),
    ("CLAUDE.md", "# T\n\n<!-- standards-version: 1.0.0 -->\n"),
    ("CLAUDE.md", "# Title\nUse `<!-- standards-version: X.Y.Z -->` on line 1.\n"),
    ("AGENTS.md", ""),
    ("skills/x/SKILL.md", BOM + "---\nname: x\n---\nbody\n"),
    ("skills/x/SKILL.md", "---\r\nname: x\r\nstandards-version: 1.0.0\r\n---\r\n"),
    ("rules/x.mdc", "---\nname: x\n"),
    ("rules/x.mdc", ""),
])
def test_write_then_detect_round_trips(name, text):
    path = Path(name)
    out = write_signal(path, text, "1.10.1")
    result = detect_signal(path, out.encode("utf-8"))
    assert result is not None and not result.malformed and result.raw_value == "1.10.1"
    assert out.startswith(BOM) == text.startswith(BOM), "BOM must be preserved"
    if "\r\n" in text:
        assert out.count("\n") == out.count("\r\n"), "CRLF must be preserved"
    assert write_signal(path, out, "1.10.1") == out, "idempotent"


def test_marker_on_line_two_is_not_mistaken_for_the_signal():
    """The issue's repro: the old stamper updated a line-2 marker, leaving
    the file without a line-1 signal."""
    out = write_signal(Path("CLAUDE.md"), "# Title\n<!-- standards-version: 1.0.0 -->\n", "1.10.1")
    assert out.splitlines()[0] == "<!-- standards-version: 1.10.1 -->"


def test_prose_example_of_the_marker_is_left_alone():
    text = "<!-- standards-version: 1.0.0 -->\nWrite `<!-- standards-version: X.Y.Z -->` first.\n"
    out = write_signal(Path("AGENTS.md"), text, "1.10.1")
    assert out == "<!-- standards-version: 1.10.1 -->\nWrite `<!-- standards-version: X.Y.Z -->` first.\n"


def test_bom_skill_keeps_its_single_frontmatter_block():
    """The issue's repro: the old stamper prepended a second block before
    the BOM, pushing name/description out of the block Cursor reads."""
    out = write_signal(Path("skills/x/SKILL.md"), BOM + "---\nname: x\n---\nbody\n", "1.10.1")
    assert out == BOM + "---\nstandards-version: 1.10.1\nname: x\n---\nbody\n"


def test_stamper_reports_failure_when_checker_would_not_see_the_version(tmp_path, monkeypatch, capsys):
    path = tmp_path / "AGENTS.md"
    path.write_text("# Agents\n", encoding="utf-8")
    monkeypatch.setattr(cm, "write_signal", lambda p, t, v: t)  # a broken writer
    assert cm.main(["add_comment_marker.py", str(path), "1.10.1"]) == 1
    assert "would still not carry" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "# Agents\n", "nothing written on failure"


def test_stamper_preserves_crlf_and_bom_on_disk(tmp_path):
    path = tmp_path / "SKILL.md"
    path.write_bytes(b"\xef\xbb\xbf---\r\nname: x\r\n---\r\nbody\r\n")
    assert fm.main(["add_frontmatter.py", str(path), "1.10.1"]) == 0
    assert path.read_bytes() == b"\xef\xbb\xbf---\r\nstandards-version: 1.10.1\r\nname: x\r\n---\r\nbody\r\n"


def test_drift_ignore_works_in_bom_prefixed_skill():
    content = b"\xef\xbb\xbf---\nname: x\ndrift-ignore: [version-signal]\n---\n"
    assert [p.check_name for p in extract_pragmas(Path("skills/x/SKILL.md"), content)] == ["version-signal"]


def test_stale_counts_strips_bom_prefixed_frontmatter():
    from scripts.drift_check.checks.stale_counts import _strip_frontmatter

    content = b"\xef\xbb\xbf---\ndescription: 5 rules here\n---\nbody\n"
    assert _strip_frontmatter(content) == b"body\n"
