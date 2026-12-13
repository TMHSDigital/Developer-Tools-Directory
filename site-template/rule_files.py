"""What counts as a rule file in a tool repo (#192).

One definition for the site builder (``build_site.parse_rules``, which also
feeds the catalog search index and the registry rule counts) and the drift
checker (``scripts/drift_check/snapshot.py``). It matches the scaffold: the
generated ``validate.yml`` counts ``rules/*.mdc`` and the plugin manifest
lists ``.mdc`` files, so a stray ``rules/README.md`` is never a rule.

Lives in ``site-template/`` for the same reason as ``frontmatter_split.py``:
tool-repo Pages builds sparse-check-out only that directory.
"""
from __future__ import annotations

from pathlib import Path

RULE_SUFFIX = ".mdc"


def is_rule_file(path: Path) -> bool:
    """True for a regular file under ``rules/`` that Cursor loads as a rule."""
    return path.is_file() and path.suffix.lower() == RULE_SUFFIX
