"""#156: scaffold registration uses lifecycle-correct defaults and refuses,
before writing, any entry the registry validator would reject."""
from __future__ import annotations

import json
import sys
from itertools import product
from pathlib import Path

import pytest

from scripts.validate_registry import validate
from tests.conftest import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scaffold"))
import generator  # noqa: E402


def _entry(**kw):
    args = dict(name="Probe Tool", slug="probe-tool", description="probe", repo_type="cursor-plugin",
                skill_count=0, rule_count=0, license_key="cc-by-nc-nd-4.0")
    args.update(kw)
    return generator.build_registry_entry(**args)


def _registry(tmp_path: Path, entries: list) -> Path:
    (tmp_path / "registry.json").write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    return tmp_path


def test_default_status_and_category_come_from_the_standards():
    from scripts import validate_registry as vr

    e = _entry()
    assert e["status"] == "experimental"
    assert e["category"] == vr.DEFAULT_CATEGORY


@pytest.mark.parametrize(
    "license_key, kind",
    list(product(sorted(generator.LICENSE_FILES), ["cursor-plugin", "mcp-server", "deployed-service"])),
)
def test_every_license_type_archetype_combination_validates(license_key, kind):
    e = _entry(
        license_key=license_key,
        repo_type="cursor-plugin" if kind == "cursor-plugin" else "mcp-server",
        deployed_service=kind == "deployed-service",
    )
    existing = json.loads((REPO_ROOT / "registry.json").read_text(encoding="utf-8"))
    assert validate(existing + [e]) == []


def test_case_variant_duplicate_repo_is_refused_before_writing(tmp_path):
    existing = _entry(slug="other-slug")
    existing["repo"] = "tmhsdigital/PROBE-TOOL"
    root = _registry(tmp_path, [existing])
    before = (root / "registry.json").read_bytes()
    with pytest.raises(generator.ScaffoldError, match="already contains repo"):
        generator.register_in_registry(root, _entry(), run_sync=False, verbose=False)
    assert (root / "registry.json").read_bytes() == before


def test_entry_the_validator_rejects_is_refused_before_writing(tmp_path):
    root = _registry(tmp_path, [])
    before = (root / "registry.json").read_bytes()
    bad = _entry()
    bad["category"] = "not-a-category"
    with pytest.raises(generator.ScaffoldError, match="would fail validation"):
        generator.register_in_registry(root, bad, run_sync=False, verbose=False)
    assert (root / "registry.json").read_bytes() == before


def test_valid_entry_is_written(tmp_path):
    root = _registry(tmp_path, [])
    generator.register_in_registry(root, _entry(category="ai", topics=["mcp", "local-ai"]),
                                   run_sync=False, verbose=False)
    written = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    assert written[0]["category"] == "ai" and written[0]["topics"] == ["mcp", "local-ai"]
    assert validate(written) == []


@pytest.mark.parametrize("kwargs, message", [
    ({"status": "active"}, "status must be one of"),
    ({"category": "nope"}, "category must be one of"),
])
def test_generate_repo_rejects_bad_status_or_category_before_rendering(tmp_path, kwargs, message):
    with pytest.raises(generator.ScaffoldError, match=message):
        generator.generate_repo(name="Probe Tool", description="probe", output=str(tmp_path),
                                register=False, verbose=False, **kwargs)
    assert not any(tmp_path.iterdir()), "nothing rendered"
