import json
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
    cfg = load_config(REPO_ROOT / "standards" / "drift-checker.config.json")
    assert "steam-mcp" in cfg.repos
