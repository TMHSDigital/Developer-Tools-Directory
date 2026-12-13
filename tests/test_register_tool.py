"""#183: scripts/register_tool.py builds a schema-valid registry entry for an
existing repo, and --write registers it through the scaffold path."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import register_tool as rt
from scripts import sync_from_registry as sync
from scripts import validate_registry as v
from tests.test_search_refresh_sync import _catalog_copy

CC = "Attribution-NonCommercial-NoDerivatives 4.0 International\n"


def _plugin(root: Path) -> Path:
    (root / ".cursor-plugin").mkdir(parents=True)
    (root / ".cursor-plugin" / "plugin.json").write_text(
        json.dumps({"name": "acme", "displayName": "Acme Developer Tools",
                    "description": "Plugin for Acme.", "keywords": ["acme"]}), encoding="utf-8")
    for s in ("one", "two"):
        (root / "skills" / s).mkdir(parents=True)
        (root / "skills" / s / "SKILL.md").write_text(f"---\nname: {s}\ndescription: x\n---\n", encoding="utf-8")
    (root / "rules").mkdir()
    (root / "rules" / "acme.mdc").write_text("---\ndescription: r\nglobs: []\n---\n# Rule\n", encoding="utf-8")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("on: push\n", encoding="utf-8")
    (root / "LICENSE").write_text(CC, encoding="utf-8")
    return root


def _server(root: Path, **pkg) -> Path:
    root.mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"name": "@tmhs/acme-mcp", "description": "Acme MCP.", **pkg}), encoding="utf-8")
    (root / "mcp-tools.json").write_text(json.dumps([{"name": "a"}, {"name": "b"}, {"name": "c"}]), encoding="utf-8")
    (root / "LICENSE").write_text(CC, encoding="utf-8")
    return root


ABOUT = {"description": "Acme tools for Cursor.", "homepage": "https://tmhsdigital.github.io/Acme/",
         "topics": ["acme", "cursor-plugin"], "language": "Python", "license": "NOASSERTION"}


def test_plugin_entry_is_valid_and_counted(tmp_path):
    e = rt.build_entry("TMHSDigital/Acme-Developer-Tools", _plugin(tmp_path / "r"), ABOUT)
    assert v.validate([e]) == []
    assert (e["type"], e["slug"], e["name"]) == ("cursor-plugin", "acme-developer-tools", "Acme Developer Tools")
    assert (e["skills"], e["rules"], e["mcpTools"]) == (2, 1, 0)
    assert e["license"] == "CC-BY-NC-ND-4.0" and e["hasCI"] is True and e["pagesType"] == "static"
    assert e["description"] == ABOUT["description"] and e["topics"] == ABOUT["topics"]


def test_server_entry_uses_package_name_and_mcp_tools(tmp_path):
    e = rt.build_entry("TMHSDigital/Acme-MCP", _server(tmp_path / "r"), None)
    assert v.validate([e]) == []
    assert (e["type"], e["npm"], e["mcpTools"], e["name"]) == ("mcp-server", "@tmhs/acme-mcp", 3, "Acme MCP")
    assert e["pagesType"] == "none" and e["homepage"] == "" and e["hasCI"] is False


def test_deployed_service_omits_npm(tmp_path):
    root = _server(tmp_path / "r")
    (root / ".drift-check.json").write_text('{"archetype": "deployed-service"}', encoding="utf-8")
    e = rt.build_entry("TMHSDigital/Acme-MCP", root, None, status="active")
    assert e.get("archetype") == "deployed-service" and "npm" not in e
    assert v.validate([e]) == []


def test_overrides_win(tmp_path):
    e = rt.build_entry("TMHSDigital/Acme", _plugin(tmp_path / "r"), ABOUT, name="Acme", status="beta",
                       category="productivity", topics=["x"], language="Go", license_id="MIT")
    assert (e["name"], e["status"], e["category"], e["topics"], e["language"], e["license"]) == (
        "Acme", "beta", "productivity", ["x"], "Go", "MIT")


@pytest.mark.parametrize("setup,needle", [
    (lambda r: r.mkdir(), "repo type"),
    (lambda r: (_plugin(r), (r / "LICENSE").write_text("All rights reserved\n", encoding="utf-8")), "license"),
])
def test_unresolvable_fields_are_errors(tmp_path, setup, needle):
    root = tmp_path / "r"
    setup(root)
    with pytest.raises(rt.RegisterError, match=needle):
        rt.build_entry("TMHSDigital/Acme", root, ABOUT)


def test_bad_repo_slug(tmp_path):
    with pytest.raises(rt.RegisterError, match="OWNER/NAME"):
        rt.build_entry("../x", _plugin(tmp_path / "r"), ABOUT)


def test_print_mode_outputs_a_valid_entry(tmp_path, capsys):
    root = _plugin(tmp_path / "r")
    assert rt.main(["--repo", "TMHSDigital/Acme", "--local", str(root)], fetch=lambda _r: ABOUT) == 0
    assert v.validate([json.loads(capsys.readouterr().out)]) == []


def test_write_registers_and_syncs(tmp_path):
    catalog = _catalog_copy(tmp_path)
    root = _plugin(tmp_path / "r")
    args = ["--repo", "TMHSDigital/Acme", "--local", str(root), "--write", "--registry-root", str(catalog)]
    assert rt.main(args, fetch=lambda _r: ABOUT) == 0
    registry = json.loads((catalog / "registry.json").read_text(encoding="utf-8"))
    assert registry[-1]["slug"] == "acme" and v.validate(registry) == []
    assert "Acme Developer Tools" in (catalog / "README.md").read_text(encoding="utf-8")
    assert sync.sync_all(catalog, check=True) is False
    # A second run is refused instead of duplicating the entry.
    assert rt.main(args, fetch=lambda _r: ABOUT) == 1
    assert len(json.loads((catalog / "registry.json").read_text(encoding="utf-8"))) == len(registry)


# #360: the scaffold and register_tool share one entry builder, so both
# produce the same fields, in the same order, with the same defaults.
@pytest.mark.parametrize("kind,deployed", [("cursor-plugin", False), ("mcp-server", False), ("mcp-server", True)])
def test_scaffold_and_register_builders_agree(tmp_path, kind, deployed):
    from scaffold import generator

    if kind == "cursor-plugin":
        root = _plugin(tmp_path / "r")
    else:
        root = _server(tmp_path / "r")
        if deployed:
            (root / ".drift-check.json").write_text('{"archetype": "deployed-service"}', encoding="utf-8")
    registered = rt.build_entry("TMHSDigital/Acme", root, ABOUT)
    scaffolded = generator.build_registry_entry(
        name="Acme", slug="acme", description="x", repo_type=kind, skill_count=0,
        rule_count=0, license_key="cc-by-nc-nd-4.0", deployed_service=deployed,
    )
    assert list(registered) == list(scaffolded)
    assert registered["extras"] == scaffolded["extras"] == {}
    assert registered["category"] == scaffolded["category"] == v.DEFAULT_CATEGORY
    assert v.validate([registered]) == [] and v.validate([scaffolded]) == []


def test_make_entry_defaults():
    from scaffold import generator

    common = dict(repo="O/x", slug="x", description="d", homepage="", skills=0, rules=0,
                  mcp_tools=0, topics=[], status="experimental", license_id="MIT")
    plugin = generator.make_entry(name="X", repo_type="cursor-plugin", npm="@tmhs/x", **common)
    assert plugin["language"] == "Python" and "npm" not in plugin and "archetype" not in plugin
    server = generator.make_entry(name="X", repo_type="mcp-server", npm="@tmhs/x", **common)
    assert server["language"] == "TypeScript" and server["npm"] == "@tmhs/x"
    deployed = generator.make_entry(name="X", repo_type="mcp-server", npm="@tmhs/x",
                                    archetype="deployed-service", **common)
    assert deployed["archetype"] == "deployed-service" and "npm" not in deployed
