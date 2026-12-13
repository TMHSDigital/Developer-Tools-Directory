"""The one ``---`` frontmatter splitter (#317).

Used by the site builder (``build_site.py``) and by the drift checker
(``scripts/drift_check``: signals, pragma, stale_counts). It lives here,
not under ``scripts/``, because tool-repo Pages workflows sparse-check-out
only ``site-template/``; the drift checker always has the whole repo.

Pure stdlib, and works on ``str`` or ``bytes`` alike.
"""
from __future__ import annotations

from typing import AnyStr, List, NamedTuple, Optional, Union


class Frontmatter(NamedTuple):
    """A split frontmatter block.

    ``lines``: the lines between the fences, line endings (LF and any CR)
    removed. Line ``k`` of the list is line ``k + 2`` of the file.
    ``body``: the text after the closing fence line, byte for byte as in
    the input, so it is a suffix of it. Empty for an unclosed block.
    ``closed``: False when the block ran to end of file with no closing
    fence (only returned with ``allow_unclosed=True``).
    """

    lines: List[Union[str, bytes]]
    body: Union[str, bytes]
    closed: bool


def split_frontmatter(
    text: AnyStr, *, allow_unclosed: bool = False
) -> Optional[Frontmatter]:
    """Split a leading ``---`` frontmatter block off ``text``.

    Rules:

    - A leading UTF-8 BOM is ignored.
    - Lines end at LF; a CR before it (CRLF) is dropped from ``lines``.
      Other characters ``str.splitlines`` treats as breaks are not breaks.
    - The opening fence must be the first line; both fences are ``---`` at
      column 0, trailing whitespace allowed. An indented ``---`` is
      content (it can sit inside a YAML block scalar).
    - The first fence line after the opening one closes the block, so a
      ``---`` rule later in the body stays in the body.
    - Empty input, or input whose first line is not a fence, has no
      frontmatter: returns None.
    - An unclosed block returns None by default (stale_counts and the site
      builder then treat the whole file as body). With
      ``allow_unclosed=True`` the block runs to end of file instead, which
      is what the drift checker's signal and pragma readers want: a marker
      in a file whose closing fence was lost is still found.
    """
    if isinstance(text, bytes):
        bom, nl, cr, fence = b"\xef\xbb\xbf", b"\n", b"\r", b"---"
    else:
        bom, nl, cr, fence = "﻿", "\n", "\r", "---"
    if text.startswith(bom):
        text = text[len(bom):]
    lines = text.split(nl)
    if lines[0].rstrip() != fence:
        return None
    for i in range(1, len(lines)):
        if lines[i].rstrip() == fence:
            block = [line.rstrip(cr) for line in lines[1:i]]
            return Frontmatter(block, nl.join(lines[i + 1:]), True)
    if not allow_unclosed:
        return None
    return Frontmatter([line.rstrip(cr) for line in lines[1:]], text[:0], False)
