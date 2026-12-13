"""Load ``standards/drift-checker.config.json`` (Decision 6).

The config has three tiers (globals, types, repos). ``DriftConfig.resolve``
in ``models.py`` merges them for a given slug/type; this module is just the
loader.

Missing file is not an error - the whole point of the config is to
override defaults, so a missing config yields a permissive empty
``DriftConfig`` with ``signal_policy=same-major-minor``. Malformed JSON
IS an error; the caller (CLI) surfaces that as exit code 2.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from .checks import (
    broken_refs,
    placeholders,
    required_refs,
    required_workflows,
    stale_counts,
    version_signal,
    workflow_content,
)
from .models import DriftConfig


DEFAULT_CONFIG_PATH = Path("standards/drift-checker.config.json")


class ConfigError(Exception):
    """Raised when the config file is present but malformed."""


# The only policy compare_policy implements. Any other value is rejected
# rather than silently treated as this one (#192).
SUPPORTED_SIGNAL_POLICIES = ("same-major-minor",)

# Every registered check's NAME. A skip_checks entry outside this set is a
# typo that would otherwise be ignored silently (#348).
KNOWN_CHECK_NAMES = frozenset(
    m.NAME
    for m in (
        broken_refs,
        placeholders,
        required_refs,
        required_workflows,
        stale_counts,
        version_signal,
        workflow_content,
    )
)


def load_config(path: Path | None = None) -> DriftConfig:
    """Load a DriftConfig from disk. Missing file -> defaults."""
    p = path if path is not None else DEFAULT_CONFIG_PATH
    if not p.is_file():
        return DriftConfig(
            repos={},
            types={},
            globals={"signal_policy": "same-major-minor"},
        )
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"malformed JSON in {p}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigError(f"expected object at root of {p}, got {type(data).__name__}")

    repos = _require_mapping(data.get("repos", {}), "repos", p)
    types_ = _require_mapping(data.get("types", {}), "types", p)
    globals_ = _require_mapping(data.get("globals", {}), "globals", p)

    if "signal_policy" not in globals_:
        globals_ = {**globals_, "signal_policy": "same-major-minor"}

    tiers = [("globals", globals_)]
    tiers += [(f"types.{k}", v) for k, v in types_.items()]
    tiers += [(f"repos.{k}", v) for k, v in repos.items()]
    for where, tier in tiers:
        if isinstance(tier, dict) and "signal_policy" in tier:
            if tier["signal_policy"] not in SUPPORTED_SIGNAL_POLICIES:
                raise ConfigError(
                    f"{p}: {where}.signal_policy must be one of "
                    f"{', '.join(SUPPORTED_SIGNAL_POLICIES)}; got {tier['signal_policy']!r}"
                )
        if isinstance(tier, dict) and "skip_checks" in tier:
            _validate_skip_checks(tier["skip_checks"], where, p)

    return DriftConfig(repos=repos, types=types_, globals=globals_)


def _validate_skip_checks(value: object, where: str, path: Path) -> None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{path}: {where}.skip_checks must be a list of check names")
    unknown = sorted(set(value) - KNOWN_CHECK_NAMES)
    if unknown:
        raise ConfigError(
            f"{path}: {where}.skip_checks has unknown check name(s) "
            f"{', '.join(repr(u) for u in unknown)}; known checks: "
            f"{', '.join(sorted(KNOWN_CHECK_NAMES))}"
        )


def _require_mapping(value: object, key: str, path: Path) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: '{key}' must be an object, got {type(value).__name__}")
    return value
