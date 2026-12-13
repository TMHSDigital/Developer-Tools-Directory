"""#269: the scaffold refuses bad input before writing anything, and refuses
a render the drift checker would classify as 'unknown'."""
from __future__ import annotations

import shutil
import sys

import pytest

from tests.conftest import REPO_ROOT

pytest.importorskip("jinja2")
sys.path.insert(0, str(REPO_ROOT / "scaffold"))
import generator  # noqa: E402


def _catalog(tmp_path):
    root = tmp_path / "catalog"
    root.mkdir()
    shutil.copy2(REPO_ROOT / "registry.json", root / "registry.json")
    return root


@pytest.mark.parametrize("kwargs,needle", [
    ({"repo_type": "plugin"}, "unknown repo type"),
    ({"license_key": "gpl"}, "unknown license"),
    ({"repo_type": "cursor-plugin", "deployed_service": True}, "--deployed-service"),
])
def test_bad_input_is_refused_before_anything_is_written(tmp_path, kwargs, needle):
    catalog = _catalog(tmp_path)
    before = (catalog / "registry.json").read_bytes()
    out = tmp_path / "out"
    with pytest.raises(generator.ScaffoldError, match=needle):
        generator.generate_repo(name="Reject Probe", description="x", output=str(out),
                                registry_root=catalog, verbose=False, **kwargs)
    assert not out.exists() or not any(out.iterdir())
    assert (catalog / "registry.json").read_bytes() == before


def test_born_unknown_render_is_refused(tmp_path):
    empty = tmp_path / "rendered"
    empty.mkdir()
    with pytest.raises(generator.ScaffoldError, match="born-unknown"):
        generator._resolve_repo_type(empty, "cursor-plugin")


def test_resolve_repo_type_returns_the_detected_type(tmp_path):
    repo = tmp_path / "rendered"
    (repo / ".cursor-plugin").mkdir(parents=True)
    (repo / ".cursor-plugin" / "plugin.json").write_text("{}", encoding="utf-8")
    assert generator._resolve_repo_type(repo, "cursor-plugin") == "cursor-plugin"


# #301: release.yml publishes a prerelease VERSION (#185), so the scaffold
# must accept one and derive the action pins from the core MAJOR.MINOR.
@pytest.mark.parametrize("raw,expected", [
    ("1.21.0", (1, 21, 0)),
    ("1.21.0-rc1", (1, 21, 0)),
    ("2.0.0-beta.2+build.7", (2, 0, 0)),
    ("1.21.0+sha.abc", (1, 21, 0)),
])
def test_meta_version_accepts_prerelease_and_build(tmp_path, monkeypatch, raw, expected):
    version = tmp_path / "VERSION"
    version.write_text(raw + "\n", encoding="utf-8")
    monkeypatch.setattr(generator, "VERSION_FILE", version)
    assert generator.read_meta_version() == expected


@pytest.mark.parametrize("raw", ["1.21", "v1.21.0", "1.21.0-", "1.21.0 rc1"])
def test_meta_version_still_rejects_malformed_values(tmp_path, monkeypatch, raw):
    version = tmp_path / "VERSION"
    version.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(generator, "VERSION_FILE", version)
    with pytest.raises(generator.ScaffoldError, match="not a valid semver"):
        generator.read_meta_version()


def test_standards_version_stays_strict(tmp_path, monkeypatch):
    standards = tmp_path / "STANDARDS_VERSION"
    standards.write_text("1.10.0-rc1", encoding="utf-8")
    monkeypatch.setattr(generator, "STANDARDS_VERSION_FILE", standards)
    with pytest.raises(generator.ScaffoldError, match="not a valid semver"):
        generator.read_standards_version()


def test_prerelease_version_renders_core_pins(tmp_path, monkeypatch):
    version = tmp_path / "VERSION"
    version.write_text("1.21.0-rc1\n", encoding="utf-8")
    monkeypatch.setattr(generator, "VERSION_FILE", version)
    repo = generator.generate_repo(name="Pre Probe", description="x", output=str(tmp_path / "out"),
                                   register=False, verbose=False)
    drift = (tmp_path / "out" / "pre-probe" / ".github" / "workflows" / "drift-check.yml")
    assert repo and "drift-check@v1.21\n" in drift.read_text(encoding="utf-8")
