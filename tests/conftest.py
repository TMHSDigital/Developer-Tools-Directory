"""Shared pytest configuration: add the repo root to sys.path so tests can
``import scripts.drift_check`` without an install step."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "drift_check"


def git_env(**extra: str) -> dict:
    """Environment for tests that drive git, directly or through a workflow
    script run under bash: the user's global and system config are ignored
    and commit and tag signing are off, so a contributor who signs by
    default gets no prompts or failures (#354)."""
    env = dict(os.environ)
    env.update({
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "commit.gpgsign",
        "GIT_CONFIG_VALUE_0": "false",
        "GIT_CONFIG_KEY_1": "tag.gpgsign",
        "GIT_CONFIG_VALUE_1": "false",
    })
    env.update(extra)
    return env


def git(repo: Path, *args: str) -> str:
    """Run git in a test repository, isolated by :func:`git_env`, with a
    fixed identity. Raises on failure; returns stdout."""
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t",
         "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        cwd=repo, env=git_env(), check=True, capture_output=True, text=True,
    ).stdout

# CI sets DTD_REQUIRE_TEST_DEPS=1 so a missing optional test dependency
# fails the run instead of letting pytest.importorskip silently drop the
# modules that need it (#165).
if os.environ.get("DTD_REQUIRE_TEST_DEPS") == "1":
    import jinja2  # noqa: F401
    import yaml  # noqa: F401
    import jsonschema  # noqa: F401
