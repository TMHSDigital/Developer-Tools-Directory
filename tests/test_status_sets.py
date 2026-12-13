"""#171: one definition of each status set, and the lifecycle standard
matches what the scripts do."""
from __future__ import annotations

from scripts import check_fleet_about, sync_from_registry as sync
from scripts import validate_registry as v
from scripts.drift_check import cli
from tests.conftest import REPO_ROOT


def _e(status, slug=None, **kw):
    e = {"name": slug or status, "slug": slug or status, "repo": f"o/{slug or status}",
         "type": "cursor-plugin", "description": "d", "homepage": "", "skills": 1,
         "rules": 1, "mcpTools": 1, "topics": [], "status": status}
    e.update(kw)
    return e


def test_status_sets():
    assert v.STATUSES == ("experimental", "beta", "active", "maintenance", "deprecated", "archived")
    assert v.COUNTED_STATUSES == set(v.STATUSES) - {"archived"}
    assert v.FLEET_LIVE_STATUSES == {"experimental", "beta", "active", "maintenance"}
    assert set(sync.STATUS_ORDER) == set(v.STATUSES) and sync.STATUS_ORDER[0] == "active"


def test_aggregate_counts_every_status_but_archived():
    entries = [_e(s) for s in v.STATUSES]
    assert sync.aggregate_stats(entries) == {"repos": 5, "skills": 5, "rules": 5, "mcpTools": 5}


def test_catalog_hides_archived_rows():
    entries = [_e(s) for s in v.STATUSES]
    rows = sync.render_tool_rows(entries)
    assert 'data-status="archived"' not in rows
    assert rows.count('<tr class="row') == 5
    # The Status column sorts the most usable statuses first.
    ranks = {s: rows.split(f'data-status="{s}" data-rank="')[1].split('"')[0] for s in v.STATUSES if s != "archived"}
    assert ranks["active"] == "0" and int(ranks["deprecated"]) > int(ranks["experimental"])


def test_fleet_about_skips_only_archived():
    seen = []
    def fetch(repo):
        seen.append(repo)
        return {"description": "d", "homepage": "", "topics": []}
    check_fleet_about.check([_e(s) for s in v.STATUSES], fetch)
    assert sorted(seen) == sorted(f"o/{s}" for s in v.STATUSES if s != "archived")


def test_drift_all_covers_live_statuses(tmp_path):
    import json
    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps([_e(s) for s in v.STATUSES]), encoding="utf-8")
    repos = cli._expand_all_repos(tmp_path)
    assert sorted(repos) == sorted(f"o/{s}" for s in ("experimental", "beta", "active", "maintenance"))


def test_lifecycle_standard_matches():
    text = (REPO_ROOT / "standards" / "lifecycle.md").read_text(encoding="utf-8")
    assert "count only `active` and `maintenance`" not in text
    assert "every status except `archived`" in text
    assert "COUNTED_STATUSES" in text and "FLEET_LIVE_STATUSES" in text
