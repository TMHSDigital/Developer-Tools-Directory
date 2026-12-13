"""#181: catalog search matches every word of the query, in any order,
across camelCase / snake_case names. The logic runs in node against the
page's own search functions."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT
from tests.test_catalog_single_render import _inline_scripts


def _search_helpers() -> str:
    js = _inline_scripts()
    start = js.index("function splitWords(")
    end = js.index("function buildIndex(")
    return js[start:end]


def test_search_requires_every_word_and_has_no_html_sink():
    js = _inline_scripts()
    assert "toks.every(" in js
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_words_and_tokens_behave():
    script = _search_helpers() + """
const text = words('Unity Developer Tools Shader Development docker_composeLogs');
const has = q => tokens(q).every(t => text.indexOf(t) !== -1);
console.log(JSON.stringify({
  reordered: has('shader unity'),
  multi: has('docker compose logs'),
  ident: has('docker_composelogs'),
  miss: has('unity python'),
  blank: tokens('   ').length,
}));
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=REPO_ROOT)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {
        "reordered": True, "multi": True, "ident": True, "miss": False, "blank": 0,
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_query_is_split_like_the_index():
    """#335: kebab-case, snake_case and camelCase queries match a name
    indexed in another identifier style."""
    script = _search_helpers() + """
const text = words('docker_containerLogs lookup_native_tool');
const has = q => tokens(q).every(t => text.indexOf(t) !== -1);
console.log(JSON.stringify([
  'container-logs', 'container_logs', 'lookup-native', 'containerLogs',
  'docker_containerLogs', 'Lookup Native',
].map(has).concat([has('container-volumes')])));
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, cwd=REPO_ROOT)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [True] * 6 + [False]


def test_empty_state_and_reset():
    """#196: an empty result says so, points at Build a tool, and offers a
    reset of the search and the stack."""
    html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert '<div class="empty-state" id="emptyState" hidden>' in html
    assert 'Nothing in the fleet does that yet. <a href="#build">Build it</a>.' in html
    assert '<button type="button" class="btn" id="resetFilters">' in html
    js = _inline_scripts()
    assert "empty.hidden=shown.length!==0" in js
    assert "state.q='';state.stack='';state.view='caps';input.value='';apply();input.focus()" in js
