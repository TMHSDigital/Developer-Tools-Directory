"""In-process unit tests for site-template/build_site.py parsers (#158).

build_site renders every fleet Pages site; these cover the parsers directly
instead of only through the two subprocess smoke tests.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import build_site  # noqa: E402

CHANGELOG = """# Changelog

## [3.0.0] - 2026-03-01

### Added

- three

## [2.0.0] - 2026-02-01

### Added

- two added

### Fixed

- two fixed

## [1.0.0] - 2026-01-01

### Added

- one
"""


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


# ------------------------------- changelog ----------------------------------


def test_no_duplicated_section_with_three_releases(tmp_path):
    entries = build_site.parse_changelog(_repo(tmp_path, {"CHANGELOG.md": CHANGELOG}), max_entries=2)
    assert [e["version"] for e in entries] == ["3.0.0", "2.0.0"]
    assert [s["heading"] for s in entries[1]["sections"]] == ["Added", "Fixed"]
    assert entries[1]["sections"][1]["entries"] == ["two fixed"]


def test_max_entries_is_respected_and_last_entry_kept_when_under_limit(tmp_path):
    repo = _repo(tmp_path, {"CHANGELOG.md": CHANGELOG})
    assert [e["version"] for e in build_site.parse_changelog(repo, max_entries=1)] == ["3.0.0"]
    all_three = build_site.parse_changelog(repo, max_entries=5)
    assert [e["version"] for e in all_three] == ["3.0.0", "2.0.0", "1.0.0"]
    assert all_three[2]["sections"][0]["entries"] == ["one"]


def test_unreleased_is_skipped_wherever_it_appears(tmp_path):
    text = (
        "## [Unreleased]\n\n### Added\n\n- pending\n\n"
        "## [1.1.0] - 2026-02-01\n\n### Added\n\n- shipped\n\n"
        "## [unreleased]\n\n- stray\n\n"
        "## [1.0.0] - 2026-01-01\n\n### Fixed\n\n- old\n"
    )
    entries = build_site.parse_changelog(_repo(tmp_path, {"CHANGELOG.md": text}), max_entries=5)
    assert [e["version"] for e in entries] == ["1.1.0", "1.0.0"]
    assert entries[0]["sections"] == [{"heading": "Added", "entries": ["shipped"]}]


def test_missing_changelog_is_empty(tmp_path):
    assert build_site.parse_changelog(tmp_path) == []


# --------------------------------- rules ------------------------------------


def test_globs_after_description_keep_their_scope(tmp_path):
    repo = _repo(tmp_path, {"rules/x-ts.mdc": (
        '---\ndescription: TypeScript style\nglobs: ["**/*.ts", "**/*.tsx"]\nalwaysApply: false\n---\n# X\n'
    )})
    [rule] = build_site.parse_rules(repo)
    assert rule == {"name": "X Ts", "description": "TypeScript style", "scope": "**/*.ts, **/*.tsx"}


def test_globs_as_yaml_list(tmp_path):
    repo = _repo(tmp_path, {"rules/x.mdc": (
        '---\ndescription: Secrets\nglobs:\n  - "**/*.env*"\n  - "**/secrets/**"\nalwaysApply: false\n---\n'
    )})
    assert build_site.parse_rules(repo)[0]["scope"] == "**/*.env*, **/secrets/**"


def test_scope_key_and_bom(tmp_path):
    repo = _repo(tmp_path, {"rules/x.mdc": "﻿---\nscope: src/**\ndescription: 'Quoted'\n---\n"})
    [rule] = build_site.parse_rules(repo)
    assert (rule["description"], rule["scope"]) == ("Quoted", "src/**")


def test_rule_without_frontmatter_uses_first_body_line(tmp_path):
    repo = _repo(tmp_path, {"rules/plain.md": "# Plain Rule\n\nAlways do the thing.\n"})
    [rule] = build_site.parse_rules(repo)
    assert (rule["description"], rule["scope"]) == ("Always do the thing.", "")


def test_empty_globs_list_has_no_scope(tmp_path):
    repo = _repo(tmp_path, {"rules/x.mdc": "---\ndescription: TODO\nglobs: []\n---\n"})
    assert build_site.parse_rules(repo)[0]["scope"] == ""


# ------------------------------ frontmatter ---------------------------------


def test_frontmatter_fallbacks():
    assert build_site.parse_frontmatter("no block\n") == ({}, "no block\n")
    assert build_site.parse_frontmatter("---\nname: x\n") == ({}, "---\nname: x\n"), "unclosed block"
    meta, body = build_site.parse_frontmatter("﻿---\nName: X\n---\nbody\n")
    assert meta == {"name": "X"} and body == "body\n"


# ------------------------------- mcp tools ----------------------------------


def test_non_list_mcp_tools_json_is_ignored(tmp_path):
    repo = _repo(tmp_path, {"mcp-tools.json": json.dumps({"tools": [{"name": "x"}]})})
    assert build_site.load_mcp_tools(repo) == []
    (tmp_path / "mcp-tools.json").write_text(json.dumps([{"name": "x"}]), encoding="utf-8")
    assert build_site.load_mcp_tools(repo) == [{"name": "x"}]
