"""Smoke tests for site-template/build_site.py: a minimal cursor-plugin
repo and a minimal mcp-server repo must both render, and repo-supplied text
must be HTML-escaped."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SITE = REPO_ROOT / "site-template" / "build_site.py"

pytest.importorskip("jinja2")

HOSTILE = '<script>alert(1)</script> & "quotes"'


def _site(**extra) -> str:
    """Minimal site.json matching what the scaffold emits."""
    site = {
        "accent": "#7c3aed",
        "links": {"github": "https://github.com/TMHSDigital/Sample"},
        "installSteps": ["Install it"],
    }
    site.update(extra)
    return json.dumps(site)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build(repo: Path, out: Path) -> str:
    result = subprocess.run(
        [sys.executable, str(BUILD_SITE), "--repo-root", str(repo), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return (out / "index.html").read_text(encoding="utf-8")


def test_cursor_plugin_site_renders_and_escapes(tmp_path: Path):
    repo = tmp_path / "plugin"
    _write(repo / "site.json", _site(title="Sample Plugin", description=HOSTILE))
    _write(
        repo / ".cursor-plugin" / "plugin.json",
        json.dumps({
            "name": "sample-plugin",
            "displayName": "Sample Plugin",
            "description": HOSTILE,
            "version": "1.2.3",
            "repository": "https://github.com/TMHSDigital/Sample-Plugin",
            "license": "CC-BY-NC-ND-4.0",
        }),
    )
    _write(
        repo / "skills" / "first-skill" / "SKILL.md",
        "---\nname: first-skill\ndescription: Does the first thing\n---\n# First\n",
    )
    _write(repo / "rules" / "style.mdc", "---\ndescription: Style rule\n---\nBody\n")
    _write(
        repo / "mcp-tools.json",
        json.dumps([{"name": "sample_tool", "description": HOSTILE, "category": "General"}]),
    )
    _write(
        repo / "CHANGELOG.md",
        "# Changelog\n\n## [Unreleased]\n\n## [1.2.3] - 2026-01-01\n\n### Fixed\n\n- A fix\n",
    )

    html = _build(repo, tmp_path / "out")
    assert "Sample Plugin" in html
    assert "Does the first thing" in html
    assert "sample_tool" in html
    assert "1.2.3" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_mcp_server_site_renders_from_package_json(tmp_path: Path):
    repo = tmp_path / "server"
    _write(repo / "site.json", _site(description="A sample server"))
    _write(
        repo / "package.json",
        json.dumps({
            "name": "@tmhs/sample-mcp",
            "version": "0.4.0",
            "description": "A sample server",
            "repository": {"url": "git+https://github.com/TMHSDigital/sample-mcp.git"},
            "license": "CC-BY-NC-ND-4.0",
        }),
    )
    _write(repo / "mcp-tools.json", json.dumps([{"name": "do_thing", "description": "x"}]))

    html = _build(repo, tmp_path / "out")
    assert "Sample MCP" in html
    assert "do_thing" in html
    assert "0.4.0" in html


# --- In-process unit tests for the parsers (#158, #309, #329, #330) ---

sys.path.insert(0, str(REPO_ROOT / "site-template"))
import build_site as bs  # noqa: E402

BOM = "\ufeff"


def _changelog(repo: Path, releases: list[tuple[str, list[str]]], unreleased: bool = True) -> None:
    parts = ["# Changelog\n"]
    if unreleased:
        parts.append("## [Unreleased]\n\n### Added\n\n- Not yet\n")
    for version, sections in releases:
        parts.append(f"## [{version}] - 2026-01-01\n")
        parts.extend(f"### {s}\n\n- {s} in {version}\n" for s in sections)
    _write(repo / "CHANGELOG.md", "\n".join(parts))


@pytest.mark.parametrize("count", [0, 1, 2, 3, 5])
def test_changelog_lists_each_section_once(tmp_path: Path, count: int):
    releases = [(f"{n}.0.0", ["Added", "Fixed"]) for n in range(count, 0, -1)]
    _changelog(tmp_path, releases)
    entries = bs.parse_changelog(tmp_path, max_entries=2)
    assert [e["version"] for e in entries] == [v for v, _ in releases][:2]
    for entry in entries:
        assert [s["heading"] for s in entry["sections"]] == ["Added", "Fixed"]
        assert all(len(s["entries"]) == 1 for s in entry["sections"])


def test_changelog_issue_158_repro(tmp_path: Path):
    _changelog(tmp_path, [("3.0.0", ["Added"]), ("2.0.0", ["Added", "Fixed"]), ("1.0.0", ["Added"])])
    entries = bs.parse_changelog(tmp_path)
    assert [s["heading"] for s in entries[1]["sections"]] == ["Added", "Fixed"]


def test_changelog_skips_unreleased_and_honours_max_entries(tmp_path: Path):
    _changelog(tmp_path, [("2.0.0", ["Added"]), ("1.0.0", ["Added"])])
    assert [e["version"] for e in bs.parse_changelog(tmp_path, max_entries=1)] == ["2.0.0"]
    assert bs.parse_changelog(tmp_path, max_entries=0) == []
    assert bs.parse_changelog(tmp_path / "missing") == []


@pytest.mark.parametrize(
    "frontmatter",
    [
        "description: Style rule\nglobs: **/*.ts\nalwaysApply: false\n",
        "globs: **/*.ts\ndescription: Style rule\n",
        "description: Style rule\nscope: **/*.ts\n",
        'description: "Style rule"\nglobs: ["**/*.ts"]\n',
    ],
)
def test_rule_keeps_description_and_scope_in_any_order(tmp_path: Path, frontmatter: str):
    _write(tmp_path / "rules" / "style.mdc", f"---\n{frontmatter}---\n\n# Style\n\nBody\n")
    [rule] = bs.parse_rules(tmp_path)
    assert (rule["description"], rule["scope"]) == ("Style rule", "**/*.ts")


def test_rule_without_frontmatter_uses_first_body_line(tmp_path: Path):
    _write(tmp_path / "rules" / "plain-rule.mdc", "# Plain\n\nUse tabs: always.\n")
    [rule] = bs.parse_rules(tmp_path)
    assert rule == {"name": "Plain Rule", "description": "Use tabs: always.", "scope": ""}


def test_only_mdc_files_are_rules_for_the_site_and_the_drift_checker(tmp_path: Path):
    """#192: one rule-file test. A rules/README.md or a .md note is not a
    rule for the site, the search index counts, or the drift checker."""
    from scripts.drift_check.snapshot import _collect_paths

    _write(tmp_path / "rules" / "style.mdc", "---\ndescription: Style\n---\n")
    _write(tmp_path / "rules" / "UPPER.MDC", "---\ndescription: Upper\n---\n")
    _write(tmp_path / "rules" / "README.md", "# About these rules\n")
    _write(tmp_path / "rules" / "notes.md", "Notes\n")
    (tmp_path / "rules" / "nested.mdc").mkdir()
    site_rules = sorted(r["name"] for r in bs.parse_rules(tmp_path))
    drift_rules = sorted(p.name for p in _collect_paths(tmp_path) if p.parent.name == "rules")
    assert site_rules == ["Style", "UPPER"]
    assert drift_rules == ["UPPER.MDC", "style.mdc"]


def test_rule_with_scaffold_placeholder_globs_has_no_scope(tmp_path: Path):
    _write(tmp_path / "rules" / "r.mdc", "---\ndescription: R\nglobs: []\nalwaysApply: false\n---\n")
    assert bs.parse_rules(tmp_path)[0]["scope"] == ""


def test_skill_frontmatter_and_h1_fallbacks(tmp_path: Path):
    _write(tmp_path / "skills" / "no-meta" / "SKILL.md", "# Heading Name\n\nFirst paragraph.\n")
    _write(tmp_path / "skills" / "bare" / "SKILL.md", "Just text.\n")
    _write(tmp_path / "skills" / "unclosed" / "SKILL.md", "---\nname: x\nNo closing fence.\n")
    by_cat = {s["category"]: s for s in bs.parse_skills(tmp_path)}
    assert (by_cat["no-meta"]["name"], by_cat["no-meta"]["description"]) == ("Heading Name", "First paragraph.")
    assert (by_cat["bare"]["name"], by_cat["bare"]["description"]) == ("Bare", "Just text.")
    assert by_cat["unclosed"]["name"] == "Unclosed"


def test_bom_inputs_parse_like_plain_ones(tmp_path: Path):
    """#309: a UTF-8 BOM (common from Windows editors) must not hide the
    frontmatter or break JSON parsing."""
    _write(tmp_path / "skills" / "s" / "SKILL.md", BOM + "---\nname: My Skill\ndescription: Does it\n---\n# H\n")
    _write(tmp_path / "rules" / "r.mdc", BOM + "---\ndescription: Rule text\nglobs: *.py\n---\n")
    _write(tmp_path / "mcp-tools.json", BOM + json.dumps([{"name": "t"}]))
    _write(tmp_path / "site.json", BOM + _site())
    _changelog(tmp_path, [("1.0.0", ["Added"])])
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(BOM + changelog.read_text(encoding="utf-8"), encoding="utf-8")
    [skill] = bs.parse_skills(tmp_path)
    assert (skill["name"], skill["description"]) == ("My Skill", "Does it")
    [rule] = bs.parse_rules(tmp_path)
    assert (rule["description"], rule["scope"]) == ("Rule text", "*.py")
    assert bs.load_mcp_tools(tmp_path) == [{"name": "t"}]
    assert bs.load_json(tmp_path / "site.json")["accent"] == "#7c3aed"
    assert bs.parse_changelog(tmp_path)[0]["version"] == "1.0.0"


def test_non_list_mcp_tools_is_ignored(tmp_path: Path):
    _write(tmp_path / "mcp-tools.json", json.dumps({"tools": [{"name": "t"}]}))
    assert bs.load_mcp_tools(tmp_path) == []


@pytest.mark.parametrize("bad_file", ["site.json", "mcp-tools.json", "package.json"])
def test_malformed_json_names_the_file(tmp_path: Path, bad_file: str):
    """#329: a typo in an input file fails with the file's path, not a bare traceback."""
    repo = tmp_path / "server"
    _write(repo / "site.json", _site(description="x"))
    _write(repo / "package.json", json.dumps({"name": "@tmhs/x-mcp", "version": "1.0.0"}))
    _write(repo / "mcp-tools.json", json.dumps([{"name": "t"}]))
    _write(repo / bad_file, '{"name": "t",}')
    result = subprocess.run(
        [sys.executable, str(BUILD_SITE), "--repo-root", str(repo), "--out", str(tmp_path / "out")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert result.stderr.startswith("ERROR: ")
    assert bad_file in result.stderr
    assert "Traceback" not in result.stderr


def test_descriptions_are_cut_at_a_word_boundary(tmp_path: Path):
    long = "alpha " * 60
    _write(tmp_path / "skills" / "s" / "SKILL.md", f"---\nname: s\ndescription: {long}\n---\n")
    _write(tmp_path / "rules" / "r.mdc", f"---\ndescription: {long}\n---\n")
    for item in (bs.parse_skills(tmp_path)[0], bs.parse_rules(tmp_path)[0]):
        desc = item["description"]
        assert len(desc) <= 200
        assert desc.endswith("alpha...")
    assert bs.truncate("short") == "short"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("iOS Build Setup", "iOS Build Setup"),
        ("MCP Server Guide", "MCP Server Guide"),
        ("don't panic", "don't panic"),
        ("ios-mcp-setup", "iOS MCP Setup"),
        ("api_client", "API Client"),
        ("dont-panic", "Dont Panic"),
    ],
)
def test_skill_names_keep_their_casing(tmp_path: Path, raw: str, expected: str):
    _write(tmp_path / "skills" / "zz" / "SKILL.md", f"---\nname: {raw}\ndescription: d\n---\n")
    assert bs.parse_skills(tmp_path)[0]["name"] == expected


def test_rule_names_use_acronyms(tmp_path: Path):
    _write(tmp_path / "rules" / "mcp-api-style.mdc", "---\ndescription: d\n---\n")
    assert bs.parse_rules(tmp_path)[0]["name"] == "MCP API Style"


def test_mcp_categories_sort_case_insensitively():
    tools = [{"name": n, "category": c} for n, c in [("a", "build"), ("b", "Zeta"), ("c", "Alpha"), ("d", "")]]
    assert list(bs.group_by_category(tools)) == ["Alpha", "build", "General", "Zeta"]


def test_rebuild_into_existing_out_dir(tmp_path: Path):
    repo = tmp_path / "server"
    _write(repo / "site.json", _site(description="x"))
    _write(repo / "package.json", json.dumps({"name": "@tmhs/x-mcp", "version": "1.0.0"}))
    _write(repo / "assets" / "logo.txt", "v1")
    out = tmp_path / "out"
    _build(repo, out)
    _write(repo / "assets" / "logo.txt", "v2")
    _build(repo, out)
    assert (out / "assets" / "logo.txt").read_text(encoding="utf-8") == "v2"
