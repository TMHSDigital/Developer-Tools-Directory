"""Build a ``RepoSnapshot`` from a local clone or a sparse-checkout.

Session A shipped local-clone mode. Session C adds sparse-checkout for
remote tool repos (CI-mode, where the meta-repo workflow checks every
registered repo without committing 9 full clones to disk).

File discovery is restricted to the four agent-file shapes we care about:

* ``AGENTS.md`` at repo root (optional)
* ``CLAUDE.md`` at repo root (optional)
* every ``skills/<name>/SKILL.md``
* every ``rules/*.mdc``

Plus ``.cursor-plugin/plugin.json`` for repo-type detection (not parsed
into a FileSnapshot since it has no signal).

Sparse-checkout uses git directly via subprocess. The token is passed to
git through the ``GIT_CONFIG_COUNT``/``KEY``/``VALUE`` environment (an
``http.extraheader``), never in the clone URL or ``.git/config``, so it
cannot leak via the remote URL, repo state, or error messages.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, Optional, Tuple

from .pragma import extract_pragmas
from .signals import detect_signal
from .models import (
    DriftConfig,
    FileSnapshot,
    RepoSnapshot,
    RepoType,
    Version,
)


# Sparse-checkout target paths. Adding a new path here is the seam for
# Phase 3 if/when the checker grows new file types.
SPARSE_PATHS = (
    "AGENTS.md",
    "CLAUDE.md",
    "skills",
    "rules",
    ".cursor-plugin",  # plugin.json -> cursor-plugin positive marker
    "package.json",  # mcp-server positive marker (see _detect_repo_type)
    ".github/workflows",  # workflow presence for the required-workflows check
    ".drift-check.json",  # optional deployed-service archetype declaration
)

KNOWN_ARCHETYPES = frozenset({"deployed-service"})


class RemoteSnapshotError(RuntimeError):
    """Raised when sparse-checkout fails (auth, network, missing repo)."""


def list_meta_standards(meta_repo_path: Path) -> frozenset[str]:
    """Return the set of filenames (relative to ``standards/``) that exist in
    the meta-repo's ``standards/`` directory. Used by ``broken_refs`` to
    resolve ``standards/foo.md`` links.

    Session B ships the local-clone implementation. Session C will add a
    sparse-checkout variant that resolves against a specific meta-repo SHA
    for tool-repo CI runs.
    """
    std_dir = meta_repo_path / "standards"
    if not std_dir.is_dir():
        return frozenset()
    return frozenset(
        p.name for p in std_dir.iterdir()
        if p.is_file() and p.suffix.lower() == ".md"
    )


def _detect_repo_type(repo_path: Path) -> RepoType:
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


def _load_archetype(repo_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """Read `.drift-check.json` if present.

    Missing file -> ``(None, None)`` (library default). Unknown archetype,
    invalid JSON, or a non-object document -> ``(None, error)``. Do not
    infer an archetype from Dockerfile, ``private: true``, or absent npm
    ``name``.
    """
    path = repo_path / ".drift-check.json"
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid .drift-check.json: {exc}"
    if not isinstance(data, dict):
        return None, ".drift-check.json must be a JSON object"
    if "archetype" not in data:
        return None, ".drift-check.json is missing required key 'archetype'"
    value = data["archetype"]
    if not isinstance(value, str) or not value.strip():
        return None, ".drift-check.json 'archetype' must be a non-empty string"
    if value not in KNOWN_ARCHETYPES:
        known = ", ".join(sorted(KNOWN_ARCHETYPES))
        return None, (
            f"unknown archetype {value!r} in .drift-check.json "
            f"(known: {known})"
        )
    return value, None


def _collect_workflow_names(repo_path: Path) -> frozenset[str]:
    """Return the set of workflow filenames (not paths) present under
    ``.github/workflows/``. Only ``.yml`` and ``.yaml`` files count.
    Missing directory -> empty frozenset (not an error)."""
    wf_dir = repo_path / ".github" / "workflows"
    if not wf_dir.is_dir():
        return frozenset()
    return frozenset(
        p.name for p in wf_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".yml", ".yaml")
    )


def _collect_workflow_texts(repo_path: Path) -> dict[str, str]:
    """Text of each ``.yml``/``.yaml`` workflow file, keyed by filename.
    Unreadable files are skipped (presence is still reported by
    ``_collect_workflow_names``)."""
    wf_dir = repo_path / ".github" / "workflows"
    if not wf_dir.is_dir():
        return {}
    out: dict[str, str] = {}
    for p in sorted(wf_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in (".yml", ".yaml"):
            try:
                out[p.name] = p.read_bytes().decode("utf-8", errors="replace")
            except OSError:
                continue
    return out


def _collect_paths(repo_path: Path) -> list[Path]:
    out: list[Path] = []
    for name in ("AGENTS.md", "CLAUDE.md"):
        p = repo_path / name
        if p.is_file():
            out.append(p)
    skills_dir = repo_path / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.iterdir()):
            if not skill.is_dir():
                continue
            sk = skill / "SKILL.md"
            if sk.is_file():
                out.append(sk)
    rules_dir = repo_path / "rules"
    if rules_dir.is_dir():
        for rule in sorted(rules_dir.iterdir()):
            if rule.is_file() and rule.suffix.lower() == ".mdc":
                out.append(rule)
    return out


def _build_snapshot_from_path(
    repo_path: Path,
    *,
    slug: str,
    meta_version: Version,
    meta_commit: str,
    config: DriftConfig,
    warn_stream,
    meta_standards: frozenset[str],
    meta_required_refs: dict[str, dict[str, list[str]]],
) -> RepoSnapshot:
    """Shared core: turn a directory tree into a ``RepoSnapshot``. Used by
    both ``build_local_snapshot`` and ``build_remote_snapshot`` so both
    callers produce byte-identical snapshots given identical content."""
    repo_type = _detect_repo_type(repo_path)
    if repo_type == "unknown":
        warn_stream.write(
            f"warning: repo {slug} at {repo_path} has no cursor-plugin "
            f"manifest and does not match the mcp-server shape; "
            f"classifying as 'unknown'.\n"
        )

    archetype, archetype_error = _load_archetype(repo_path)

    files: Dict[Path, FileSnapshot] = {}
    for path in _collect_paths(repo_path):
        try:
            content = path.read_bytes()
        except OSError as exc:
            warn_stream.write(f"warning: could not read {path}: {exc}\n")
            continue
        rel = path.relative_to(repo_path)
        files[rel] = FileSnapshot(
            path=rel,
            content=content,
            signal=detect_signal(rel, content),
            pragmas=extract_pragmas(rel, content),
        )

    return RepoSnapshot(
        slug=slug,
        repo_type=repo_type,
        files=files,
        meta_version=meta_version,
        meta_commit=meta_commit,
        config=config.resolve(slug, repo_type),
        meta_standards=meta_standards,
        meta_required_refs=meta_required_refs,
        present_workflows=_collect_workflow_names(repo_path),
        archetype=archetype,
        archetype_error=archetype_error,
        workflow_texts=_collect_workflow_texts(repo_path),
    )


def build_local_snapshot(
    repo_path: Path,
    meta_version: Version,
    meta_commit: str,
    config: DriftConfig,
    slug: Optional[str] = None,
    warn_stream=sys.stderr,
    meta_standards: frozenset[str] | None = None,
    meta_required_refs: dict[str, dict[str, list[str]]] | None = None,
) -> RepoSnapshot:
    """Construct a RepoSnapshot by walking the local clone tree.

    ``slug`` defaults to ``repo_path.name`` if not supplied. ``warn_stream``
    is an injection seam for tests that want to capture warnings.
    """
    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        raise FileNotFoundError(f"repo path is not a directory: {repo_path}")

    return _build_snapshot_from_path(
        repo_path,
        slug=slug or repo_path.name,
        meta_version=meta_version,
        meta_commit=meta_commit,
        config=config,
        warn_stream=warn_stream,
        meta_standards=meta_standards if meta_standards is not None else frozenset(),
        meta_required_refs=meta_required_refs or {},
    )


# ---------------------------------------------------------------------------
# Remote (sparse-checkout) mode
# ---------------------------------------------------------------------------


# Per git call. A clone of the sparse fleet paths takes seconds; a call
# still running after two minutes is stalled, and a stalled repo must not
# eat the job's whole budget (#307).
GIT_TIMEOUT_SECONDS = 120


class RemoteSnapshotTimeout(RemoteSnapshotError):
    """A git call hit ``GIT_TIMEOUT_SECONDS``. Not an auth failure, so the
    anonymous retry is skipped: it would only stall again (#307)."""


def _git_auth_env(token: str) -> dict[str, str]:
    """Credentials for github.com passed through git's environment-config
    channel (``GIT_CONFIG_COUNT``/``KEY``/``VALUE``) instead of the clone URL,
    so the token never appears in argv, the process list, ``.git/config`` or
    error messages."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


def _redact(text: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _run_git(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    redact: tuple[str, ...] = (),
) -> subprocess.CompletedProcess:
    """Thin wrapper around git subprocess for testability and uniform
    error handling. Uses ``GIT_TERMINAL_PROMPT=0`` to fail fast on auth
    issues instead of hanging for input, and a timeout so a stalled
    network clone cannot block the job indefinitely. Any value in
    *redact* is masked in error messages."""
    full_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if env:
        full_env.update(env)
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            env=full_env,
            capture_output=True,
            text=True,
            # git output is UTF-8 and only reaches error messages; never let
            # the Windows locale code page garble or reject it (#308).
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise RemoteSnapshotTimeout(
            _redact(f"git {' '.join(args)} timed out after {GIT_TIMEOUT_SECONDS}s", redact)
        ) from None
    if check and result.returncode != 0:
        raise RemoteSnapshotError(
            _redact(
                f"git {' '.join(args)} failed (rc={result.returncode}): "
                f"{result.stderr.strip() or result.stdout.strip()}",
                redact,
            )
        )
    return result


def _force_remove_readonly(func, path, _exc) -> None:
    """rmtree error hook: git pack files are read-only on Windows, so clear
    the bit and retry once."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _rmtree(path: Path) -> None:
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_force_remove_readonly)
    else:  # pragma: no cover - older interpreters
        shutil.rmtree(path, onerror=_force_remove_readonly)


@contextlib.contextmanager
def _sparse_clone(
    owner: str,
    slug: str,
    gh_token: str,
    *,
    branch: str | None = None,
) -> Iterator[Path]:
    """Sparse-checkout the listed ``SPARSE_PATHS`` into a tempdir, yield
    the path, clean up on exit (errors and all)."""
    tmp = Path(tempfile.mkdtemp(prefix=f"drift-{slug}-"))
    try:
        token = (gh_token or "").strip()
        clone_url = f"https://github.com/{owner}/{slug}.git"
        clone_args = [
            "clone",
            "--filter=blob:none",
            "--sparse",
            "--depth", "1",
        ]
        if branch:
            clone_args += ["--branch", branch]
        clone_args += [clone_url, str(tmp)]
        if not token:
            # Public repos need no credentials (#260).
            _run_git(clone_args)
        else:
            try:
                _run_git(clone_args, env=_git_auth_env(token), redact=(token,))
            except RemoteSnapshotTimeout:
                # A stalled network is not a rejected token: retrying
                # anonymously would only stall a second time (#307).
                raise
            except RemoteSnapshotError as auth_exc:
                # An expired or revoked token must not take the public fleet
                # down with it (#260): retry once without credentials. A
                # private repo still fails, with the original error.
                _rmtree(tmp)
                tmp.mkdir()
                try:
                    _run_git(clone_args)
                except RemoteSnapshotError:
                    raise auth_exc from None
                print(
                    f"warning: the token was rejected for {owner}/{slug}; "
                    "cloned it without credentials (public repo). Rotate the token.",
                    file=sys.stderr,
                )
        # `--no-cone` lets us mix file-level patterns (AGENTS.md, CLAUDE.md)
        # with directory patterns (skills, rules). Cone-mode is the default
        # since git 2.35 and rejects file patterns. The deprecation warning
        # is acceptable here; the alternative (`--skip-checks`) is more
        # invasive and the patterns set is small and stable.
        _run_git(
            ["sparse-checkout", "set", "--no-cone", *SPARSE_PATHS],
            cwd=tmp,
        )
        yield tmp
    finally:
        _rmtree(tmp)


def build_remote_snapshot(
    repo_slug: str,
    meta_version: Version,
    meta_commit: str,
    config: DriftConfig,
    gh_token: str,
    *,
    owner: str = "TMHSDigital",
    branch: str | None = None,
    warn_stream=sys.stderr,
    meta_standards: frozenset[str] | None = None,
    meta_required_refs: dict[str, dict[str, list[str]]] | None = None,
) -> RepoSnapshot:
    """Sparse-checkout ``owner/repo_slug`` and snapshot it.

    The temp directory is cleaned up before this function returns,
    including on error. The slug embedded in the resulting snapshot is
    ``repo_slug`` exactly (not lowercased; keeps GitHub-canonical case).

    Raises ``RemoteSnapshotError`` if the clone or sparse-checkout fails
    (e.g. auth, network, repo missing). Caller decides whether to log and
    continue with other repos or treat as a tool error.
    """
    with _sparse_clone(owner, repo_slug, gh_token, branch=branch) as repo_path:
        return _build_snapshot_from_path(
            repo_path,
            slug=repo_slug,
            meta_version=meta_version,
            meta_commit=meta_commit,
            config=config,
            warn_stream=warn_stream,
            meta_standards=meta_standards if meta_standards is not None else frozenset(),
            meta_required_refs=meta_required_refs or {},
        )
