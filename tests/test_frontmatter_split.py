"""One table of frontmatter edge cases, run through every parser that
splits ``---`` frontmatter (#317): the drift checker's signal detector and
pragma reader, the stale-counts body stripper, and the site builder.

Each parser is reduced to the same observation: ``NOT_FOUND`` when it does
not see a frontmatter block, otherwise ``FOUND`` (parsers that only read
keys) or the body text after the block (parsers that return a body).

All four now share ``site-template/frontmatter_split.split_frontmatter``.
The rows pinned the old behavior first; the differences the shared splitter
made, all intentional, are marked ``changed`` below:

- build_site now ignores a leading BOM like the drift checker (#155).
- An indented ``---`` is never a fence. build_site used to accept an
  indented opening fence, and stale_counts and build_site an indented
  closing one; YAML puts document markers at column 0, and an indented
  ``---`` can sit inside a block scalar.

One difference is kept on purpose: signals and pragma read an unclosed
block to end of file (``allow_unclosed=True``) so a marker survives a lost
closing fence, while stale_counts and build_site treat an unclosed block as
no frontmatter, so the whole file is scanned or rendered as body.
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
from frontmatter_split import split_frontmatter  # noqa: E402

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
        # changed: build_site used to miss the block behind a BOM.
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\n", "build_site": "body\n"},
    ),
    (
        "crlf",
        b"---\r\n" + KEYS_CRLF + b"---\r\nbody\r\n",
        {"signals": FOUND, "pragma": FOUND, "stale_counts": "body\r\n", "build_site": "body\r\n"},
    ),
    (
        "unclosed",
        b"---\n" + KEYS + b"body\n",
        # kept: the readers scan to EOF, the body parsers see no block.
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
        # changed: build_site used to accept an indented opening fence.
        {"signals": NOT_FOUND, "pragma": NOT_FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
    (
        "indented-closing-fence",
        b"---\n" + KEYS + b"  ---\nbody\n",
        # changed: stale_counts and build_site used to close on an indented
        # fence; now the block is unclosed, so they see no frontmatter.
        {"signals": FOUND, "pragma": FOUND, "stale_counts": NOT_FOUND, "build_site": NOT_FOUND},
    ),
]


@pytest.mark.parametrize("parser", sorted(PARSERS))
@pytest.mark.parametrize(
    "content,expected", [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_frontmatter_table(parser, content, expected):
    assert PARSERS[parser](content) == expected[parser]


# The shared function itself, on the same table, for bytes and str input.
# Expected: (block lines, body) for a closed block, None when there is none.
SPLIT_EXPECTED = {
    "plain": ([b"name: demo", b"standards-version: 1.0.0", b"drift-ignore: stale-counts"], b"body\n"),
    "bom": ([b"name: demo", b"standards-version: 1.0.0", b"drift-ignore: stale-counts"], b"body\n"),
    "crlf": ([b"name: demo", b"standards-version: 1.0.0", b"drift-ignore: stale-counts"], b"body\r\n"),
    "unclosed": None,
    "empty": None,
    "bom-only": None,
    "no-frontmatter": None,
    "rule-inside-body": (
        [b"name: demo", b"standards-version: 1.0.0", b"drift-ignore: stale-counts"],
        b"intro\n---\nmore\n",
    ),
    "fence-trailing-space": (
        [b"name: demo", b"standards-version: 1.0.0", b"drift-ignore: stale-counts"],
        b"body\n",
    ),
    "indented-opening-fence": None,
    "indented-closing-fence": None,
}


def _as(kind, value):
    return value if kind is bytes else value.decode("utf-8")


@pytest.mark.parametrize("kind", [bytes, str], ids=["bytes", "str"])
@pytest.mark.parametrize("case_id,content", [(c[0], c[1]) for c in CASES], ids=[c[0] for c in CASES])
def test_split_frontmatter_table(kind, case_id, content):
    expected = SPLIT_EXPECTED[case_id]
    fm = split_frontmatter(_as(kind, content))
    if expected is None:
        assert fm is None
        return
    lines, body = expected
    assert fm.lines == [_as(kind, line) for line in lines]
    assert fm.body == _as(kind, body)
    assert fm.closed is True


@pytest.mark.parametrize("kind", [bytes, str], ids=["bytes", "str"])
def test_split_frontmatter_unclosed_runs_to_eof_when_allowed(kind):
    text = _as(kind, b"\xef\xbb\xbf---\r\nname: demo\r\nbody\n")
    fm = split_frontmatter(text, allow_unclosed=True)
    assert fm.lines == [_as(kind, b"name: demo"), _as(kind, b"body"), _as(kind, b"")]
    assert fm.body == _as(kind, b"")
    assert fm.closed is False


def test_split_frontmatter_body_is_suffix_of_input():
    # stale_counts computes line offsets from len(content) - len(body).
    content = b"\xef\xbb\xbf---\r\na: 1\r\n---\r\nbody\r\n"
    fm = split_frontmatter(content)
    assert content.endswith(fm.body)


def test_build_site_reads_tools_only_from_frontmatter(tmp_path):
    skill = tmp_path / "skills" / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ntools:\n  - alpha\n---\n# Demo\n\ntools:\n- not-a-tool\n",
        encoding="utf-8",
    )
    [parsed] = build_site.parse_skills(tmp_path)
    assert parsed["tools"] == ["alpha"]


def test_drift_checker_uses_the_site_template_splitter():
    from scripts.drift_check import signals
    from scripts.drift_check.checks import stale_counts

    assert signals.split_frontmatter is split_frontmatter
    assert stale_counts.split_frontmatter is split_frontmatter
