"""Stable anchor ids for skill, rule and MCP tool rows on a fleet site.

A row's id is ``<kind>-<slug>``: ``skill-<slug>``, ``rule-<slug>`` or
``tool-<slug>``, where the slug comes from the row's display name. The same
helper builds the ids on the fleet site (``build_site.py``) and in the
catalog search index (``scripts/sync_from_registry.py``), so a catalog
search hit can link straight to the row (#323).

Pure stdlib with no imports from this repo, so it stays importable from a
sparse checkout of ``site-template/`` only.
"""

from __future__ import annotations

import re

SKILL = "skill"
RULE = "rule"
TOOL = "tool"

_NON_SLUG = re.compile(r"[^a-z0-9_]+")


def slugify(name: str) -> str:
    """Lowercase *name* and turn every run of characters other than ASCII
    letters, digits and underscores into one hyphen, trimmed at both ends.
    ``fxmanifest.lua Expert`` becomes ``fxmanifest-lua-expert``; an MCP tool
    name such as ``docker_compose_up`` is kept as is. A name with no such
    characters at all slugs to ``item``."""
    slug = _NON_SLUG.sub("-", str(name).lower()).strip("-")
    return slug or "item"


def anchor_ids(kind: str, names: list[str]) -> list[str]:
    """Ids for a page's rows of one *kind*, in order. A name whose id is
    already taken gets ``-2``, ``-3`` and so on, so ids stay unique and the
    first row with a given name always has the plain id."""
    seen: set[str] = set()
    ids: list[str] = []
    for name in names:
        base = f"{kind}-{slugify(name)}"
        candidate, n = base, 1
        while candidate in seen:
            n += 1
            candidate = f"{base}-{n}"
        seen.add(candidate)
        ids.append(candidate)
    return ids
