"""#182: registry.schema.json is generated from validate_registry's
constants, kept current by the sync check, and agrees with the validator."""
from __future__ import annotations

import copy
import json

import pytest

from scripts import sync_from_registry as sync
from scripts import validate_registry as v
from tests.conftest import REPO_ROOT

jsonschema = pytest.importorskip("jsonschema")

BASE = {
    "name": "X", "repo": "TMHSDigital/X", "slug": "x", "description": "d",
    "type": "cursor-plugin", "homepage": "https://example.invalid/x/", "skills": 1,
    "rules": 0, "mcpTools": 0, "extras": {}, "topics": ["t"], "status": "active",
    "language": "Python", "license": "MIT", "pagesType": "static", "hasCI": True,
}
MCP = dict(BASE, type="mcp-server", npm="@tmhs/x")


def _with(base, **kw):
    e = copy.deepcopy(base)
    for k, val in kw.items():
        if val is ...:
            e.pop(k, None)
        else:
            e[k] = val
    return e


CASES = {
    "valid plugin": _with(BASE),
    "valid mcp": _with(MCP),
    "valid experimental mcp without npm": _with(MCP, status="experimental", npm=...),
    "valid deployed service": _with(MCP, archetype="deployed-service", npm=...),
    "valid no site": _with(BASE, pagesType="none", homepage=""),
    "missing field": _with(BASE, hasCI=...),
    "bad type": _with(BASE, type="plugin"),
    "bad status": _with(BASE, status="retired"),
    "bad license": _with(BASE, license="GPL-3.0"),
    "bad category": _with(BASE, category="games"),
    "negative count": _with(BASE, skills=-1),
    "bool count": _with(BASE, skills=True),
    "topic not string": _with(BASE, topics=[1]),
    "repo without owner": _with(BASE, repo="X"),
    "http homepage": _with(BASE, homepage="http://example.invalid/"),
    "site without homepage": _with(BASE, homepage=""),
    "unscoped npm": _with(MCP, npm="x"),
    "scope-only npm": _with(MCP, npm="@tmhs/"),
    "scope-only npm on experimental": _with(MCP, status="experimental", npm="@tmhs/"),
    "mcp without npm": _with(MCP, npm=...),
    "archetype on plugin": _with(BASE, archetype="deployed-service"),
    "deployed service with npm": _with(MCP, archetype="deployed-service"),
    "unknown field": _with(BASE, catgory="ai"),
    "version field": _with(BASE, version="1.0.0"),
    "valid deprecated": _with(BASE, status="deprecated", deprecation={"sunset": "2027-06-30"}),
    "valid archived keeps deprecation": _with(BASE, status="archived", deprecation={"sunset": "2027-06-30"}),
    "deprecated without deprecation": _with(BASE, status="deprecated"),
    "deprecation on active": _with(BASE, deprecation={"sunset": "2027-06-30"}),
    "deprecation bad sunset": _with(BASE, status="deprecated", deprecation={"sunset": "soon"}),
    "deprecation unknown key": _with(BASE, status="deprecated", deprecation={"sunset": "2027-06-30", "x": 1}),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_schema_agrees_with_validator(name):
    data = [CASES[name]]
    by_validator = not v.validate(data)
    by_schema = jsonschema.Draft202012Validator(v.json_schema()).is_valid(data)
    assert by_schema == by_validator, (name, v.validate(data))
    assert by_validator == name.startswith("valid"), name


def test_committed_schema_is_current_and_valid():
    path = REPO_ROOT / "registry.schema.json"
    assert path.read_text(encoding="utf-8") == sync.render_registry_schema()
    schema = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    registry = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
    assert jsonschema.Draft202012Validator(schema).is_valid(registry)


def test_schema_enums_come_from_the_constants():
    item = v.json_schema()["items"]
    assert item["required"] == list(v.SCHEMA)
    assert item["properties"]["status"]["enum"] == list(v.STATUSES)
    assert item["properties"]["category"]["enum"] == list(v.CATEGORIES)
    assert set(item["properties"]["license"]["enum"]) == v.VALID_LICENSES


def test_sync_check_flags_a_stale_schema(tmp_path):
    for rel in ("registry.json", "README.md", "CLAUDE.md", "VERSION", "registry.schema.json"):
        (tmp_path / rel).write_bytes((REPO_ROOT / rel).read_bytes())
    import shutil
    shutil.copytree(REPO_ROOT / "docs", tmp_path / "docs")
    shutil.copytree(REPO_ROOT / "standards", tmp_path / "standards")
    assert sync.sync_all(tmp_path, check=True) is False
    (tmp_path / "registry.schema.json").write_text("{}\n", encoding="utf-8")
    assert sync.sync_all(tmp_path, check=True) is True
