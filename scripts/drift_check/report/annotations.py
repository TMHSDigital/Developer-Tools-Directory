"""GitHub Actions workflow-command renderer (#363).

One ``::error`` or ``::warning`` line per error or warn finding, so the
runner shows each finding as an annotation instead of a single job-level
"drift detected". Info findings are not annotated.

A ``file=`` location is only given when it points at a file in the calling
checkout: the finding's repo is a ``--local`` snapshot whose root lies
inside ``$GITHUB_WORKSPACE``. Fleet (remote) findings name a file in another
repo, so they get a title instead and the path goes in the message.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Mapping, Optional

from ..models import Finding

LEVELS = {"error": "error", "warn": "warning"}


def escape_data(text: str) -> str:
    """Escape a workflow-command message (the part after ``::``)."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    """Escape a workflow-command property value (``file=``, ``title=``)."""
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def _workspace_path(
    finding: Finding,
    local_roots: Mapping[str, Path],
    workspace: Optional[str],
) -> Optional[str]:
    root = local_roots.get(finding.repo)
    if finding.file is None or root is None or not workspace:
        return None
    try:
        # Resolve the root and the workspace the same way, so a drive-less
        # path such as "/w" maps to the same drive for both. The finding's
        # file is a repo-relative path and is joined as text.
        rel_root = os.path.relpath(Path(root).resolve(), Path(workspace).resolve())
    except ValueError:  # another drive on Windows
        return None
    rel_root = rel_root.replace("\\", "/")
    file_part = Path(finding.file).as_posix()
    rel = file_part if rel_root == "." else f"{rel_root}/{file_part}"
    if rel == ".." or rel.startswith("../"):
        return None
    return rel


def render(
    findings: Iterable[Finding],
    *,
    local_roots: Optional[Mapping[str, Path]] = None,
    workspace: Optional[str] = None,
) -> str:
    lines: List[str] = []
    for f in findings:
        level = LEVELS.get(f.severity)
        if level is None:
            continue
        props = [f"title={escape_property(f'drift-check {f.check} ({f.repo})')}"]
        path = _workspace_path(f, local_roots or {}, workspace)
        message = f.message
        if path is not None:
            props.insert(0, f"file={escape_property(path)}")
        elif f.file is not None:
            message = f"{str(f.file).replace(chr(92), '/')}: {message}"
        if f.suggested_fix:
            message = f"{message} (fix: {f.suggested_fix})"
        lines.append(f"::{level} {','.join(props)}::{escape_data(message)}")
    return "".join(line + "\n" for line in lines)
