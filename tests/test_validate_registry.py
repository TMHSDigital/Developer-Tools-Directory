"""Tests for scripts/validate_registry.py."""
from __future__ import annotations

import copy
import json

import pytest

from scripts import validate_registry as vr
from tests.conftest import REPO_ROOT


def _real() -> list[dict]:
    return json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))


def _entry(**overrides) -> dict:
    base = {
        "name": "Sample",
        "repo": "TMHSDigital/Sample",
        "slug": "sample",
        "description": "d",
        "type": "cursor-plugin",
        "homepage": "https://tmhsdigital.github.io/Sample/",
        "skills": 1,
        "rules": 1,
        "mcpTools": 0,
        "extras": {},
        "topics": ["x"],
        "status": "active",
        "language": "Python",
        "license": "CC-BY-NC-ND-4.0",
        "pagesType": "static",
        "hasCI": True,
    }
    base.update(overrides)
    return base


def test_real_registry_is_valid():
    assert vr.validate(_real()) == []


def test_duplicate_slug_and_repo_rejected():
    errors = vr.validate([_entry(), _entry(name="Other")])
    assert any("duplicate slug" in e for e in errors)
    assert any("duplicate repo" in e for e in errors)


def test_homepage_required_when_pages_published():
    errors = vr.validate([_entry(homepage="")])
    assert any("homepage is required" in e for e in errors)
    assert vr.validate([_entry(homepage="", pagesType="none")]) == []


def test_npm_scope_enforced():
    errors = vr.validate([_entry(type="mcp-server", npm="@tmhsdigital/sample")])
    assert any("@tmhs/" in e for e in errors)


def test_unpublished_experimental_server_may_omit_npm():
    assert vr.validate([_entry(type="mcp-server", status="experimental")]) == []
    errors = vr.validate([_entry(type="mcp-server", status="active")])
    assert any("non-empty npm" in e for e in errors)


@pytest.mark.parametrize("field", ["skills", "rules", "mcpTools"])
def test_negative_and_bool_counts_rejected(field):
    assert vr.validate([_entry(**{field: -1})])
    assert vr.validate([_entry(**{field: True})])


def test_every_real_entry_has_a_known_category():
    """Each tool must land under a catalog filter chip (DTD#115)."""
    missing = [e["slug"] for e in _real() if e.get("category") not in vr.CATEGORIES]
    assert not missing, missing


def test_unknown_category_rejected():
    assert any("category" in e for e in vr.validate([_entry(category="nope")]))


def test_unknown_license_rejected():
    assert any("license" in e for e in vr.validate([_entry(license="GPL-3.0")]))


def test_missing_field_reported():
    entry = _entry()
    del entry["status"]
    assert any("missing required field 'status'" in e for e in vr.validate([entry]))


def test_main_exit_codes(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps([_entry()]), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([_entry(), copy.deepcopy(_entry())]), encoding="utf-8")
    assert vr.main(["x", str(good)]) == 0
    assert vr.main(["x", str(bad)]) == 1


# ------------------ #164: every error branch has a test ---------------------


def _errors_for(**overrides) -> list[str]:
    return vr.validate([_entry(**overrides)])


@pytest.mark.parametrize("homepage", ["http://tmhsdigital.github.io/x/", "javascript:alert(1)", "ftp://x"])
def test_homepage_must_be_https(homepage):
    # This rule keeps javascript: and http: URLs out of the catalog's hrefs.
    assert any("homepage must be an https URL" in e for e in _errors_for(homepage=homepage))


@pytest.mark.parametrize("repo", ["noslash", "a/b/c"])
def test_repo_must_be_owner_slash_name(repo):
    assert any("repo must be 'owner/name'" in e for e in _errors_for(repo=repo))


def test_unknown_archetype_rejected():
    errors = _errors_for(type="mcp-server", npm="@tmhs/sample", archetype="lambda")
    assert any("archetype must be one of" in e for e in errors)


def test_archetype_only_valid_for_mcp_servers():
    errors = _errors_for(archetype="deployed-service")
    assert any("archetype is only valid for mcp-server entries" in e for e in errors)


def test_deployed_service_must_omit_npm():
    errors = _errors_for(type="mcp-server", archetype="deployed-service", npm="@tmhs/sample")
    assert any("deployed-service must omit npm" in e for e in errors)
    assert vr.validate([_entry(type="mcp-server", archetype="deployed-service")]) == []


@pytest.mark.parametrize("field, value, message", [
    ("type", "vscode-extension", "type must be one of"),
    ("pagesType", "wiki", "pagesType must be one of"),
    ("status", "retired", "status must be one of"),
    ("topics", [1], "topics must be array of strings"),
    ("skills", "6", "'skills' must be int, got str"),
    ("extras", [], "'extras' must be dict, got list"),
    ("hasCI", "yes", "'hasCI' must be bool, got str"),
    ("npm", 5, "optional 'npm' must be str"),
])
def test_bad_values_are_rejected_with_a_specific_message(field, value, message):
    assert any(message in e for e in _errors_for(**{field: value}))


@pytest.mark.parametrize("data, message", [
    ({}, "registry.json must be an array"),
    ("x", "registry.json must be an array"),
    (["x"], "must be an object"),
    ([None], "must be an object"),
])
def test_wrong_registry_shapes(data, message):
    assert any(message in e for e in vr.validate(data))


def test_case_variant_duplicate_repo_rejected():
    errors = vr.validate([_entry(), _entry(slug="other", repo="tmhsdigital/SAMPLE")])
    assert any("duplicate repo" in e for e in errors)


def test_main_rejects_malformed_json(tmp_path, capsys):
    path = tmp_path / "registry.json"
    path.write_text("{", encoding="utf-8")
    assert vr.main(["x", str(path)]) == 1
    assert "cannot read" in capsys.readouterr().err


def test_main_rejects_a_missing_file(tmp_path, capsys):
    assert vr.main(["x", str(tmp_path / "nope.json")]) == 1
    assert "cannot read" in capsys.readouterr().err


# ------------------ #349: unknown and retired fields ------------------------


def test_unknown_field_rejected():
    assert any("unknown field 'catgory'" in e for e in _errors_for(catgory="ai"))


def test_version_field_rejected_by_name():
    errors = _errors_for(version="1.0.0")
    assert any("field 'version' is not allowed" in e for e in errors)


# ------------------ #350: a real CLI ---------------------------------------


def test_help_prints_usage(capsys):
    with pytest.raises(SystemExit) as exc:
        vr.main(["x", "--help"])
    assert exc.value.code == 0
    assert "usage:" in capsys.readouterr().out


# ------------------ #361: deprecation ---------------------------------------


def test_deprecated_needs_a_sunset():
    errors = _errors_for(status="deprecated")
    assert any("needs deprecation.sunset" in e for e in errors)
    assert _errors_for(status="deprecated", deprecation={"sunset": "2027-06-30"}) == []


def test_deprecation_kept_when_archived_but_not_allowed_on_active():
    assert _errors_for(status="archived", deprecation={"sunset": "2027-06-30"}) == []
    errors = _errors_for(deprecation={"sunset": "2027-06-30"})
    assert any("deprecation is only valid when status is" in e for e in errors)


@pytest.mark.parametrize("dep, message", [
    ({"sunset": "June 2027"}, "sunset must be a YYYY-MM-DD date"),
    ({"sunset": "2027-02-30"}, "sunset must be a YYYY-MM-DD date"),
    ({}, "deprecation.sunset is required"),
    ({"sunset": "2027-06-30", "replacement": ""}, "replacement must be a non-empty slug"),
    ({"sunset": "2027-06-30", "note": "x"}, "unknown field 'deprecation.note'"),
    ({"sunset": "2027-06-30", "replacement": "nope"}, "'nope' is not a registry slug"),
    ({"sunset": "2027-06-30", "replacement": "sample"}, "cannot name itself"),
])
def test_bad_deprecation_rejected(dep, message):
    assert any(message in e for e in _errors_for(status="deprecated", deprecation=dep))


def test_deprecation_replacement_names_another_entry():
    old = _entry(status="deprecated", deprecation={"sunset": "2027-06-30", "replacement": "new"})
    new = _entry(slug="new", repo="TMHSDigital/New")
    assert vr.validate([old, new]) == []


# ------------------ #320: lifecycle transitions against a base --------------


@pytest.mark.parametrize("before, after", [
    ("experimental", "beta"), ("beta", "active"), ("active", "maintenance"),
    ("active", "deprecated"), ("maintenance", "deprecated"), ("deprecated", "archived"),
    ("active", "active"),
])
def test_allowed_transitions(before, after):
    assert vr.lifecycle_errors([_entry(status=before)], [_entry(status=after)]) == []


@pytest.mark.parametrize("before, after", [
    ("experimental", "active"), ("active", "archived"), ("archived", "active"),
    ("beta", "experimental"), ("maintenance", "active"),
])
def test_disallowed_transitions(before, after):
    errors = vr.lifecycle_errors([_entry(status=before)], [_entry(status=after)])
    assert len(errors) == 1 and "%s -> %s" % (before, after) in errors[0]


def test_removal_rejected_but_rename_and_new_entries_allowed():
    assert any("removed from the registry" in e for e in vr.lifecycle_errors([_entry()], []))
    renamed = _entry(slug="renamed")
    assert vr.lifecycle_errors([_entry()], [renamed]) == []
    assert vr.lifecycle_errors([], [_entry(status="active")]) == []


def test_main_base_and_override(tmp_path, capsys):
    base = tmp_path / "base.json"
    base.write_text(json.dumps([_entry(status="experimental")]), encoding="utf-8")
    head = tmp_path / "head.json"
    head.write_text(json.dumps([_entry(status="active")]), encoding="utf-8")
    assert vr.main(["x", str(head), "--base", str(base)]) == 1
    assert "experimental -> active" in capsys.readouterr().err
    assert vr.main(["x", str(head), "--base", str(base), "--allow-lifecycle-override"]) == 0
    assert "::warning::" in capsys.readouterr().err
    assert vr.main(["x", str(head), "--base", str(tmp_path / "missing.json")]) == 1


def test_transitions_cover_every_status():
    assert set(vr.TRANSITIONS) == set(vr.STATUSES)
    assert all(t <= vr.VALID_STATUS for t in vr.TRANSITIONS.values())
