"""Public helpers for meta-repo tools that read fleet (tool) repos (#316).

One home for what register_tool, the scaffold generator, aggregate_search,
check_fleet_about and drift_check used to reach into each other's private
functions for:

* ``detect_repo_type``: the positive manifest-marker type detector
* ``shallow_clone`` / ``rmtree``: depth-1 clones and Windows-safe cleanup
* ``gh_repo_about``: ``gh repo view --json`` with UTF-8 decoding and a timeout
* ``humanize_package_name``: the site builder's package-name prettifier

Pure stdlib. Import it as ``scripts.fleet_repo`` (repo root on ``sys.path``).
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_TEMPLATE_DIR = REPO_ROOT / "site-template"

CLONE_TIMEOUT_SECONDS = 300
GH_TIMEOUT_SECONDS = 60


def detect_repo_type(repo_path: Path) -> str:
    """Detect repo type from POSITIVE per-type manifest markers only.

    Each type is keyed on a manifest file the scaffold always writes for
    that type, never on incidental directory presence:

    * ``.cursor-plugin/plugin.json`` present -> ``cursor-plugin``
    * else ``package.json`` present -> ``mcp-server`` (the mcp-server's own
      manifest and version source of truth; ``publish.yml`` reads it)
    * otherwise -> ``unknown``

    The order matters: a cursor-plugin that also ships a ``package.json``
    (build tooling, an MCP companion) is still a cursor-plugin because its
    ``plugin.json`` is checked first.

    History (DTD, PR #74 follow-up): detection previously inferred
    mcp-server from the ABSENCE of ``skills/`` and ``rules/`` plus a
    ``CLAUDE.md`` (which both types carry). That negative heuristic
    silently reclassified an mcp-server rendered WITH ``skills/`` as
    ``unknown``, dropping required-workflow enforcement. Keying on a
    positive manifest marker removes that fragility: an mcp-server is an
    mcp-server regardless of which optional directories it happens to have.
    """
    if (repo_path / ".cursor-plugin" / "plugin.json").is_file():
        return "cursor-plugin"
    if (repo_path / "package.json").is_file():
        return "mcp-server"
    return "unknown"


def _remove_readonly(func, path, _exc) -> None:
    """rmtree error hook: git pack files are read-only on Windows, so clear
    the bit and retry once."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def rmtree(path: Path) -> None:
    """``shutil.rmtree`` that also removes read-only files (git objects on
    Windows)."""
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_remove_readonly)
    else:  # pragma: no cover - older interpreters
        shutil.rmtree(path, onerror=_remove_readonly)


def shallow_clone(repo: str, dest: Path) -> bool:
    """Clone ``owner/name`` at depth 1. Returns False (with a warning) on
    failure, including a timeout or a missing git, so one unreachable repo
    does not abort a fleet-wide run."""
    try:
        result = subprocess.run(
            ["git", "clone", "--quiet", "--depth", "1", f"https://github.com/{repo}.git", str(dest)],
            capture_output=True,
            text=True,
            # Only stderr is read; decode it as UTF-8, not the Windows code page (#308).
            encoding="utf-8",
            errors="replace",
            timeout=CLONE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        print(f"warning: clone timed out after {CLONE_TIMEOUT_SECONDS}s for {repo}", file=sys.stderr)
        return False
    except OSError as exc:
        print(f"warning: clone could not start for {repo}: {exc}", file=sys.stderr)
        return False
    if result.returncode != 0:
        print(f"warning: clone failed for {repo}: {result.stderr.strip()}", file=sys.stderr)
        return False
    return True


class GhRepoViewError(Exception):
    """``gh repo view`` could not read the repo. ``ran`` is False when gh
    never finished (timeout, missing binary) and True when it exited
    non-zero; ``str(exc)`` is the cause (gh's first stderr line)."""

    def __init__(self, cause: str, *, ran: bool) -> None:
        super().__init__(cause)
        self.ran = ran


def gh_repo_about(repo: str, fields: str) -> dict[str, Any]:
    """Raw ``gh repo view <repo> --json <fields>`` data. gh writes UTF-8; the
    Windows locale code page would turn a non-ASCII description into
    mojibake (#308). Raises ``GhRepoViewError`` instead of letting a timeout
    or a missing ``gh`` abort the caller."""
    try:
        result = subprocess.run(
            ["gh", "repo", "view", repo, "--json", fields],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GH_TIMEOUT_SECONDS,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise GhRepoViewError(str(exc), ran=False) from exc
    if result.returncode != 0:
        lines = (result.stderr or "").strip().splitlines()
        cause = lines[0].strip() if lines else f"gh exited {result.returncode}"
        raise GhRepoViewError(cause, ran=True)
    return json.loads(result.stdout or "{}")


def humanize_package_name(name: str) -> str:
    """The site builder's display name for a package or repo name (the
    implementation stays in ``site-template/build_site.py``, which tool
    repos run on its own)."""
    if str(SITE_TEMPLATE_DIR) not in sys.path:
        sys.path.insert(0, str(SITE_TEMPLATE_DIR))
    from build_site import _humanize_package_name

    return _humanize_package_name(name)
