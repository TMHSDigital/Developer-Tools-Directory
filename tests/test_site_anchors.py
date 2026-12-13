"""Fleet-site row anchors and catalog deep links (#323).

One helper (site-template/site_anchors.py) gives skill, rule and MCP tool
rows their ids on the fleet site and in the catalog search index, so a
catalog search hit can link to ``<homepage>#<kind>-<slug>``."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

SITE_TEMPLATE = REPO_ROOT / "site-template"
sys.path.insert(0, str(SITE_TEMPLATE))
import site_anchors  # noqa: E402

from scripts import sync_from_registry as sync  # noqa: E402


# --- The slug helper ---

@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Shader Development", "shader-development"),
        ("fxmanifest.lua Expert", "fxmanifest-lua-expert"),
        ("docker_compose_up", "docker_compose_up"),
        ("docker_containerLogs", "docker_containerlogs"),
        ("  iOS / MCP -- Setup!  ", "ios-mcp-setup"),
        ("Café Tools", "cafe-tools"),
        ("!!!", "item"),
        ("", "item"),
    ],
)
def test_slugify(name: str, slug: str):
    assert site_anchors.slugify(name) == slug


def test_anchor_ids_prefix_kind_and_stay_unique():
    ids = site_anchors.anchor_ids("skill", ["Build", "build", "Build!", "Deploy"])
    assert ids == ["skill-build", "skill-build-2", "skill-build-3", "skill-deploy"]
    assert site_anchors.anchor_ids("tool", []) == []


def test_ids_are_valid_fragment_text():
    for name in ("A & B", "<x>", 'q"uote', "tab\there"):
        (anchor,) = site_anchors.anchor_ids("rule", [name])
        assert re.fullmatch(r"rule-[a-z0-9_-]+", anchor), anchor


def test_helper_imports_from_a_sparse_site_template_checkout(tmp_path: Path):
    """Tool repos' pages.yml checks out site-template/ alone."""
    sparse = tmp_path / "_template"
    shutil.copytree(SITE_TEMPLATE, sparse, ignore=shutil.ignore_patterns("__pycache__", "fonts"))
    result = subprocess.run(
        [sys.executable, "-c", "import build_site, site_anchors; print(build_site.anchor_ids is site_anchors.anchor_ids)"],
        cwd=sparse,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


# --- Ids on the fleet site ---

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build(repo: Path, out: Path) -> str:
    result = subprocess.run(
        [sys.executable, str(SITE_TEMPLATE / "build_site.py"), "--repo-root", str(repo), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return (out / "index.html").read_text(encoding="utf-8")


def _repo(tmp_path: Path, tools: list[dict]) -> Path:
    pytest.importorskip("jinja2")
    repo = tmp_path / "plugin"
    _write(repo / "site.json", json.dumps({"links": {"github": "https://github.com/TMHSDigital/Sample"}}))
    _write(
        repo / ".cursor-plugin" / "plugin.json",
        json.dumps({"displayName": "Sample", "description": "d", "version": "1.0.0"}),
    )
    _write(repo / "skills" / "shader-dev" / "SKILL.md", "---\nname: Shader Development\ndescription: x\n---\n")
    _write(repo / "skills" / "lua" / "SKILL.md", "---\nname: fxmanifest.lua Expert\ndescription: y\n---\n")
    _write(repo / "rules" / "lua-style.mdc", "---\ndescription: Style\n---\nBody\n")
    _write(repo / "mcp-tools.json", json.dumps(tools))
    return repo


@pytest.mark.parametrize("grouped", [False, True])
def test_site_rows_carry_ids(tmp_path: Path, grouped: bool):
    cats = ["Build", "Logs"] if grouped else ["General", "General"]
    tools = [
        {"name": "docker_compose_up", "description": "a", "category": cats[0]},
        {"name": "docker_containerLogs", "description": "b", "category": cats[1]},
    ]
    html = _build(_repo(tmp_path, tools), tmp_path / "out")
    assert '<details class="skill-row" id="skill-shader-development">' in html
    assert '<details class="skill-row" id="skill-fxmanifest-lua-expert">' in html
    assert '<tr id="rule-lua-style">' in html
    assert '<tr data-tool id="tool-docker_compose_up">' in html
    assert '<tr data-tool id="tool-docker_containerlogs">' in html
    ids = re.findall(r'\sid="((?:skill|rule|tool)-[^"]*)"', html)
    assert len(ids) == len(set(ids)) == 5


def test_site_script_opens_anchor_and_reads_q(tmp_path: Path):
    html = _build(_repo(tmp_path, [{"name": "t", "description": "d"}]), tmp_path / "out")
    script = html[html.rindex("<script>"):]
    assert "get('q')" in script
    assert "hashchange" in script
    assert "scrollIntoView" in script
    assert "innerHTML" not in script and "eval(" not in script


def test_assign_anchors_dedupes_and_skips_non_objects():
    import build_site

    skills = [{"name": "Build"}, {"name": "Build"}]
    tools = [{"name": "x"}, "not-a-tool"]
    build_site.assign_anchors(skills, [], tools)
    assert [s["anchor"] for s in skills] == ["skill-build", "skill-build-2"]
    assert tools[0]["anchor"] == "tool-x"


# --- Ids in the catalog search index ---

def _entry(slug: str, pages_type: str, homepage: str) -> dict:
    return {
        "name": slug, "slug": slug, "repo": f"TMHSDigital/{slug}", "type": "cursor-plugin",
        "pagesType": pages_type, "homepage": homepage,
    }


def test_index_anchors_match_the_site_ids_for_fleet_sites_only():
    names = {"skills": ["Shader Development", "Build", "Build"], "rules": ["Lua Style"], "mcpTools": ["docker_containerLogs"]}
    entries = [
        _entry("fleet", "static", "https://tmhsdigital.github.io/fleet/"),
        _entry("docs", "mkdocs", "https://tmhsdigital.github.io/docs/"),
        _entry("npm", "none", "https://www.npmjs.com/package/@tmhs/npm"),
    ]
    existing = {e["slug"]: dict(names) for e in entries}
    index = {e["slug"]: e for e in sync.build_search_index(entries, existing)}

    import build_site

    skills = [{"name": n} for n in names["skills"]]
    rules = [{"name": n} for n in names["rules"]]
    tools = [{"name": n} for n in names["mcpTools"]]
    build_site.assign_anchors(skills, rules, tools)
    assert index["fleet"]["anchors"] == {
        "skills": [s["anchor"] for s in skills],
        "rules": [r["anchor"] for r in rules],
        "mcpTools": [t["anchor"] for t in tools],
    }
    assert "anchors" not in index["docs"]
    assert "anchors" not in index["npm"]


def test_aggregate_refresh_recomputes_anchors(tmp_path: Path):
    import aggregate_search

    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps([_entry("fleet", "static", "https://tmhsdigital.github.io/fleet/")]), encoding="utf-8")
    repo = tmp_path / "fleet"
    _write(repo / "skills" / "new" / "SKILL.md", "---\nname: Fresh Skill\ndescription: x\n---\n")
    existing = {"fleet": {"skills": ["Old Skill"], "rules": [], "mcpTools": []}}
    (entry,) = aggregate_search.build_index(registry, {"fleet": repo}, existing)
    assert entry["skills"] == ["Fresh Skill"]
    assert entry["anchors"]["skills"] == ["skill-fresh-skill"]


def test_committed_index_has_anchors_for_every_static_site():
    registry = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
    index = {e["slug"]: e for e in json.loads((REPO_ROOT / "docs" / "search-index.json").read_text(encoding="utf-8"))}
    for tool in registry:
        entry = index.get(tool["slug"])
        if entry is None:
            continue
        if tool.get("pagesType") == "static" and tool.get("homepage"):
            for field in sync.SEARCH_ARRAY_FIELDS:
                assert len(entry["anchors"][field]) == len(entry[field]), (tool["slug"], field)
        else:
            assert "anchors" not in entry, tool["slug"]


# --- The catalog match hint links to the row ---

def _catalog_script() -> str:
    html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    start = html.index("var LISTS=")
    return html[start:html.index("function readUrl", start)]


def test_catalog_hint_builds_a_link_without_html_sinks():
    script = _catalog_script()
    assert "el('a',null,text)" in script
    assert "a.setAttribute('href',href)" in script
    assert "idx.homepage+'#'+id" in script
    assert "innerHTML" not in script and "eval(" not in script


def test_catalog_hint_link_runs_in_node():
    """Run the catalog's capability and hint matching on an index entry: a
    fleet site gets ``<homepage>#<id>``, a tool without anchors gets plain
    text."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    start = html.index("function splitWords")
    helpers = html[start:html.index("function buildIndex", start)]
    matching = html[html.index("var LISTS="):html.index("function el(")]
    program = helpers + matching + """
var fleet={name:words('Sample'),skills:['Shader Development'],rules:[],mcpTools:['docker_containerLogs'],
  homepage:'https://tmhsdigital.github.io/sample/',anchors:{skills:['skill-shader-development'],rules:[],mcpTools:['tool-docker_containerlogs']}};
var plain={name:words('Other'),skills:['Shader Development'],rules:[],mcpTools:[],homepage:'',anchors:null};
console.log(JSON.stringify([findMatchSource(fleet,tokens('container logs')),findMatchSource(plain,tokens('shader')),
  capMatches(fleet,tokens('sample shader')),capMatches(fleet,tokens('zzz'))]));
"""
    result = subprocess.run([node, "-e", program], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    linked, plain, caps, none = json.loads(result.stdout)
    assert linked == {
        "label": "MCP tool", "name": "docker_containerLogs",
        "href": "https://tmhsdigital.github.io/sample/#tool-docker_containerlogs",
    }
    assert plain == {"label": "Skill", "name": "Shader Development", "href": ""}
    # A word in the tool's own name does not have to match the capability.
    assert caps == [{"label": "Skill", "name": "Shader Development",
                     "href": "https://tmhsdigital.github.io/sample/#skill-shader-development"}]
    assert none == []
