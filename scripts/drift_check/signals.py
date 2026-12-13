"""Position-strict detection of ``standards-version`` signals (Q6).

Two file formats, two position rules:

* prose files (``AGENTS.md``, ``CLAUDE.md``) - first non-BOM line must be
  an HTML comment of the form ``<!-- standards-version: X.Y.Z -->``.
  Internal whitespace is flexible; canonical form has single spaces.
* metadata files (``SKILL.md``, ``.mdc``) - the ``standards-version`` key
  must live inside the first ``---``-fenced YAML block.

Return semantics:

* ``None`` - no signal at the strict position. The file may still contain
  the literal string ``standards-version`` somewhere else, but we do not
  consider that a signal. That distinction is important for the check:
  "no signal" is error, "signal found but malformed" is also error but
  with a different message and a location.
* ``SignalResult(malformed=True, version=None)`` - something at the right
  position that looks like our marker but does not parse as a version.

We deliberately do not import ``yaml`` here. The first-field ``key: value``
parse we need is too constrained to justify a dependency; a proper YAML
loader is invoked in ``pragma.py`` only when the field shape (array vs.
list-of-objects) demands it.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import Optional

from .semver import parse_version
from .models import SignalFormat, SignalResult


def _load_site_template_module(name: str):
    """A module shared with the site builder: the frontmatter splitter
    (#317) and the rule-file test (#192). They live in ``site-template/``
    because tool-repo Pages builds sparse-check-out only that directory; the
    drift checker always runs from a full checkout of this repo, so it loads
    them by path."""
    module = sys.modules.get(name)
    if module is None:
        path = Path(__file__).resolve().parents[2] / "site-template" / f"{name}.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


split_frontmatter = _load_site_template_module("frontmatter_split").split_frontmatter
is_rule_file = _load_site_template_module("rule_files").is_rule_file


BOM = b"\xef\xbb\xbf"
_HTML_MARKER_RE = re.compile(
    rb"^<!--\s*standards-version\s*:\s*(\S+?)\s*-->\s*$"
)
_YAML_KEY_RE = re.compile(
    rb"^standards-version\s*:\s*(.+?)\s*$"
)


def _classify_by_name(path: Path) -> Optional[SignalFormat]:
    """Map a path to its expected signal format. Returns None for files we
    do not check."""
    name = path.name.lower()
    if name in ("agents.md", "claude.md"):
        return "html-comment"
    if name == "skill.md":
        return "yaml-frontmatter"
    if path.suffix.lower() == ".mdc":
        return "yaml-frontmatter"
    return None


def _strip_bom(data: bytes) -> bytes:
    return data[len(BOM):] if data.startswith(BOM) else data


def _split_lines_keep_eol(data: bytes) -> list[bytes]:
    """Split on LF, preserving any trailing CR from a CRLF pair in the
    returned line by stripping it in-place (we do not need to round-trip;
    signal detection only cares about content)."""
    # Normalize CRLF to LF for line-matching purposes without mutating the
    # caller's bytes.
    normalized = data.replace(b"\r\n", b"\n")
    parts = normalized.split(b"\n")
    # split() produces a trailing empty element when data ends with \n;
    # preserve the real line count.
    return parts


def detect_signal(path: Path, content: bytes) -> Optional[SignalResult]:
    """Detect a ``standards-version`` signal at the strict position for the
    file's format. Returns None when no signal is found at the expected
    location (including when the marker is present elsewhere in the file)."""
    fmt = _classify_by_name(path)
    if fmt is None:
        return None

    body = _strip_bom(content)
    if not body:
        return None

    if fmt == "html-comment":
        return _detect_html_comment(body)
    return _detect_yaml_frontmatter(body)


def _detect_html_comment(body: bytes) -> Optional[SignalResult]:
    lines = _split_lines_keep_eol(body)
    if not lines:
        return None
    first = lines[0].rstrip(b"\r")
    m = _HTML_MARKER_RE.match(first)
    if not m:
        return None
    raw_value = m.group(1).decode("utf-8", errors="replace")
    version = parse_version(raw_value)
    return SignalResult(
        version=version,
        format="html-comment",
        line=1,
        raw_value=raw_value,
        malformed=version is None,
    )


def _detect_yaml_frontmatter(body: bytes) -> Optional[SignalResult]:
    # An unclosed block runs to EOF: a marker is still found when the
    # closing fence was lost.
    fm = split_frontmatter(body, allow_unclosed=True)
    if fm is None:
        return None
    for i, line in enumerate(fm.lines):
        m = _YAML_KEY_RE.match(line)
        if not m:
            continue
        raw_value = m.group(1).decode("utf-8", errors="replace").strip()
        # Strip surrounding quotes if a value was quoted in YAML.
        if len(raw_value) >= 2 and raw_value[0] == raw_value[-1] and raw_value[0] in ("'", '"'):
            raw_value = raw_value[1:-1]
        version = parse_version(raw_value)
        return SignalResult(
            version=version,
            format="yaml-frontmatter",
            line=i + 2,
            raw_value=raw_value,
            malformed=version is None,
        )
    return None


# ---------------------------------------------------------------------------
# Writing (used by the --fix stampers, #155)
# ---------------------------------------------------------------------------

_BOM_CHAR = "﻿"
_HTML_MARKER_LINE_RE = re.compile(r"^<!--\s*standards-version\s*:\s*\S*?\s*-->\s*$")
_YAML_FENCE_STR_RE = re.compile(r"^---\s*$")
_YAML_KEY_STR_RE = re.compile(r"^(standards-version\s*:\s*)(.*?)\s*$")


def write_signal(path: Path, text: str, version: str) -> str:
    """Return *text* with the ``standards-version`` signal set to *version*
    at exactly the position ``detect_signal`` reads it from.

    Same rules as detection, so ``detect_signal(write_signal(x))`` always
    reports *version*:

    * prose files: the marker must be line 1. A marker on line 1 is
      replaced; otherwise a new marker line is inserted above line 1. Marker
      text anywhere else (a prose example, an old marker on line 3) is left
      alone.
    * metadata files: the key lives in the first ``---`` block. An existing
      key in that block is rewritten; otherwise the key is added as the
      first key; a file without a block gets one. An unclosed block counts
      as running to end of file, as in detection.

    A leading BOM and the file's line endings (LF or CRLF) are preserved.
    Raises ``ValueError`` for files that carry no signal.
    """
    fmt = _classify_by_name(path)
    if fmt is None:
        raise ValueError(f"{path} does not carry a standards-version signal")

    bom = _BOM_CHAR if text.startswith(_BOM_CHAR) else ""
    body = text[len(bom):]
    eol = "\r\n" if "\r\n" in body else "\n"
    lines = body.split(eol) if body else []

    if fmt == "html-comment":
        marker = f"<!-- standards-version: {version} -->"
        if lines and _HTML_MARKER_LINE_RE.match(lines[0]):
            lines[0] = marker
        else:
            lines.insert(0, marker)
            if len(lines) == 1:
                lines.append("")
        return bom + eol.join(lines)

    # yaml-frontmatter
    key_line = f"standards-version: {version}"
    if lines and _YAML_FENCE_STR_RE.match(lines[0]):
        close = next(
            (i for i in range(1, len(lines)) if _YAML_FENCE_STR_RE.match(lines[i])),
            len(lines),
        )
        for i in range(1, close):
            m = _YAML_KEY_STR_RE.match(lines[i])
            if m:
                lines[i] = m.group(1) + version
                return bom + eol.join(lines)
        lines.insert(1, key_line)
        return bom + eol.join(lines)
    return bom + eol.join(["---", key_line, "---"] + (lines or [""]))
