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
