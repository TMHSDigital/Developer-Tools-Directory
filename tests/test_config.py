import json
import sys
from pathlib import Path

import pytest

from scripts.drift_check.config import ConfigError, load_config


def test_missing_file_returns_defaults(tmp_path: Path):
    cfg = load_config(tmp_path / "nope.json")
    assert cfg.repos == {}
    assert cfg.types == {}
    assert cfg.globals == {"signal_policy": "same-major-minor"}


def test_malformed_raises(tmp_path: Path):
    p = tmp_path / "cfg.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_non_object_root_raises(tmp_path: Path):
    p = tmp_path / "cfg.json"
    p.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_resolve_repo_override_wins(tmp_path: Path):
    p = tmp_path / "cfg.json"
    p.write_text(
        json.dumps(
            {
                "repos": {
                    "steam-mcp": {"skip_checks": ["required-refs"]},
                },
                "types": {
                    "mcp-server": {"skip_checks": ["stale-counts"]},
                },
                "globals": {"signal_policy": "same-major-minor"},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(p)
    resolved = cfg.resolve("steam-mcp", "mcp-server")
    assert "required-refs" in resolved.skip_checks
    assert "stale-counts" in resolved.skip_checks
    assert resolved.signal_policy == "same-major-minor"


def test_resolve_type_only(tmp_path: Path):
    p = tmp_path / "cfg.json"
    p.write_text(
        json.dumps(
            {
                "types": {"mcp-server": {"skip_checks": ["required-refs"]}},
                "globals": {"signal_policy": "same-major-minor"},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(p)
    resolved = cfg.resolve("some-other-repo", "mcp-server")
    assert resolved.skip_checks == frozenset({"required-refs"})


@pytest.mark.parametrize("doc", [
    {"globals": {"signal_policy": "exact-match"}},
    {"types": {"mcp-server": {"signal_policy": "major-only"}}},
    {"repos": {"x": {"signal_policy": ""}}},
])
def test_unsupported_signal_policy_is_rejected(tmp_path: Path, doc):
    """#192: only same-major-minor is implemented; any other value used to be
    loaded and silently ignored."""
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ConfigError, match="signal_policy"):
        load_config(p)


def test_supported_policy_in_a_repo_tier_loads(tmp_path: Path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"repos": {"x": {"signal_policy": "same-major-minor"}}}), encoding="utf-8")
    assert load_config(p).resolve("x", "cursor-plugin").signal_policy == "same-major-minor"


def test_resolve_empty_defaults(tmp_path: Path):
    cfg = load_config(tmp_path / "missing.json")
    resolved = cfg.resolve("x", "cursor-plugin")
    assert resolved.skip_checks == frozenset()
    assert resolved.signal_policy == "same-major-minor"


def test_real_shipped_config_loads():
    from tests.conftest import REPO_ROOT
    path = REPO_ROOT / "standards" / "drift-checker.config.json"
    cfg = load_config(path)
    assert "required-refs" in cfg.resolve("x", "mcp-server").skip_checks
    # #348: no dead keys. ``version`` was never read and an empty repos
    # override is a no-op.
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "version" not in raw
    for slug, tier in raw.get("repos", {}).items():
        assert tier, f"repos.{slug} override is empty"
        assert tier.get("skip_checks", ["x"]) != [], f"repos.{slug} has empty skip_checks"


def test_known_check_names_match_registered_checks():
    import scripts.drift_check.checks as checks_pkg
    from scripts.drift_check.config import KNOWN_CHECK_NAMES

    names = {
        sys.modules[getattr(checks_pkg, cls).__module__].NAME
        for cls in checks_pkg.__all__
    }
    assert KNOWN_CHECK_NAMES == names


@pytest.mark.parametrize("doc,where", [
    ({"globals": {"skip_checks": ["stale-count"]}}, "globals"),
    ({"types": {"mcp-server": {"skip_checks": ["required-ref"]}}}, "types.mcp-server"),
    ({"repos": {"x": {"skip_checks": ["broken-refs", "nope"]}}}, "repos.x"),
])
def test_unknown_skip_check_name_is_rejected(tmp_path: Path, doc, where):
    """#348: a typo in skip_checks used to be ignored, so the check still ran."""
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ConfigError, match=rf"{where}\.skip_checks has unknown check name") as exc:
        load_config(p)
    assert "known checks:" in str(exc.value)


@pytest.mark.parametrize("value", ["required-refs", [1], {"a": 1}])
def test_non_list_skip_checks_is_rejected(tmp_path: Path, value):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"globals": {"skip_checks": value}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="must be a list of check names"):
        load_config(p)


def test_every_registered_check_name_is_accepted(tmp_path: Path):
    from scripts.drift_check.config import KNOWN_CHECK_NAMES

    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"globals": {"skip_checks": sorted(KNOWN_CHECK_NAMES)}}), encoding="utf-8")
    assert load_config(p).resolve("x", "cursor-plugin").skip_checks == KNOWN_CHECK_NAMES
