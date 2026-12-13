"""One table of frontmatter edge cases, run through every parser that
splits ``---`` frontmatter (#317): the drift checker's signal detector and
pragma reader, the stale-counts body stripper, and the site builder.

Each parser is reduced to the same observation: ``NOT_FOUND`` when it does
not see a frontmatter block, otherwise ``FOUND`` (parsers that only read
keys) or the body text after the block (parsers that return a body).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scripts.drift_check.checks.stale_counts import _strip_frontmatter
from scripts.drift_check.pragma import extract_pragmas
from scripts.drift_check.signals import detect_signal

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "site-template"))
import build_site  # noqa: E402

FOUND = "found"
NOT_FOUND = "not-found"

KEYS = b"name: demo\nstandards-version: 1.0.0\ndrift-ignore: stale-counts\n"
KEYS_CRLF = KEYS.replace(b"\n", b"\r\n")
BOM = b"\xef\xbb\xbf"


def _signals(content: bytes) -> str:
    return FOUND if detect_signal(Path("SKILL.md"), content) else NOT_FOUND


def _pragma(content: bytes) -> str:
    return FOUND if extract_pragmas(Path("SKILL.md"), content) else NOT_FOUND


def _stale_counts(content: bytes) -> str:
    body = _strip_frontmatter(content)
    return NOT_FOUND if body is content else body.decode("utf-8")


def _build_site(content: bytes) -> str:
    # The raw decoded text, BOM included: read_text() drops a BOM before
    # parse_frontmatter sees it, but the parser itself is under test here.
    meta, body = build_site.parse_frontmatter(content.decode("utf-8"))
    return body if meta else NOT_FOUND


PARSERS = {
    "signals": _signals,
    "pragma": _pragma,
    "stale_counts": _stale_counts,
    "build_site": _build_site,
}

# (case id, file content, expected observation per parser)
CASES = [
    (
        "plain",
        b"---\n" + KEYS + b"---\nbody\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\n", "build_site": "body\n"},
    ),
    (
        "bom",
        BOM + b"---\n" + KEYS + b"---\nbody\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\n", "build_site": NOT_FOUND},
    ),
    (
        "crlf",
        b"---\r\n" + KEYS_CRLF + b"---\r\nbody\r\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\r\n", "build_site": "body\r\n"},
    ),
    (
        "unclosed",
        b"---\n" + KEYS + b"body\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
    (
        "empty",
        b"",
        {"signals": NOT_FOUND, "pragma": NOT_FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
    (
        "bom-only",
        BOM,
        {"signals": NOT_FOUND, "pragma": NOT_FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
    (
        "no-frontmatter",
        b"# Title\n\n" + KEYS + b"---\nafter a rule\n",
        {"signals": NOT_FOUND, "pragma": NOT_FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
    (
        "rule-inside-body",
        b"---\n" + KEYS + b"---\nintro\n---\nmore\n",
        {
            "signals": FOUND,
            "pragma": FOUND,
            "stale_counts": "intro\n---\nmore\n",
            "build_site": "intro\n---\nmore\n",
        },
    ),
    (
        "fence-trailing-space",
        b"--- \n" + KEYS + b"---  \nbody\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\n", "build_site": "body\n"},
    ),
    (
        "indented-opening-fence",
        b"  ---\n" + KEYS + b"---\nbody\n",
        {"signals": NOT_FOUND, "pragma": NOT_FOUND, "stale_counts": NOT_FOUND, "build_site": "body\n"},
    ),
    (
        "indented-closing-fence",
        b"---\n" + KEYS + b"  ---\nbody\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\n", "build_site": "body\n"},
    ),
]


@pytest.mark.parametrize("parser", sorted(PARSERS))
@pytest.mark.parametrize(
    "content,expected", [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_frontmatter_table(parser, content, expected):
    assert PARSERS[parser](content) == expected[parser]
