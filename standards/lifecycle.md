# Lifecycle

Every tool in `registry.json` has a `status` field that tracks its maturity. This document defines the allowed states, the criteria for each, and the transitions between them.

## States

| State | Meaning |
| --- | --- |
| `experimental` | Pre-0.1.0. Prototype exploring an idea. Not recommended for any use. |
| `beta` | 0.x.y. Functional but API may change. Early adopters only. |
| `active` | 1.0.0 or later. Stable API, tests in place, docs shipped. Default recommended status. |
| `maintenance` | Stable but no longer receiving new features. Security and critical bug fixes only. |
| `deprecated` | Scheduled for removal. Still installable, but users should migrate. Deprecation notice required. |
| `archived` | No longer maintained or supported. Read-only. Removed from catalog display. |

The `registry.json` schema allows all six values. CI validates.

## Criteria per state

### `experimental`

- Pre-release version (0.0.x or 0.1.0-alpha).
- No stability guarantee.
- May have skeleton tests.
- `README.md` clearly labels experimental status.
- Shown in the catalog with an "experimental" badge, and counted in the aggregate stats.

### `beta`

- Version 0.x.y where x >= 1.
- Feature-complete for its announced scope.
- Has at least one release tag.
- Has a documentation site deployed (if `pagesType` != `none`).
- Has partial test coverage (every public MCP tool smoke-tested).
- README documents known gaps.

### `active`

- Version 1.0.0 or later.
- Meets the minimum bar in [testing.md](testing.md).
- Has a documentation site deployed.
- Has run without breaking API changes for at least 30 days after reaching 1.0.0.
- Meets all checklist items in [scope.md](scope.md).
- Maintainer responds to issues within 14 days.

### `maintenance`

- Was `active` at some point.
- Owner has announced no new features will land.
- Security and critical bug fixes still shipped.
- `README.md` has a "Maintenance mode" banner.

### `deprecated`

- Announced deprecation with a sunset date (minimum 6 months from announcement).
- The `registry.json` entry carries `"deprecation": {"sunset": "YYYY-MM-DD", "replacement": "<slug>"}`. `sunset` is required while the status is `deprecated`; `replacement` is optional and names another registry entry by slug. The field stays when the entry is archived and is rejected on any other status.
- `README.md` opens with a deprecation banner linking to the replacement (if any).
- Catalog site renders the row with a muted style, the `deprecated` status, and a line in the row detail naming the sunset date and the replacement.
- Installs still work.
- No new features, no new tools, no new tests.

### `archived`

- Past the sunset date of a deprecation, or abandoned.
- GitHub repo is archived (read-only).
- Not shown on the catalog site and not counted in the aggregate stats.
- Entry remains in `registry.json` for historical record, but sorts last.

## Transitions

Allowed transitions:

```
experimental -> beta      (feature complete)
beta         -> active    (1.0.0 cut, tests, docs, 30 days stable)
active       -> maintenance  (owner decision)
active       -> deprecated   (owner decision, sunset announced)
maintenance  -> deprecated   (owner decision, sunset announced)
deprecated   -> archived     (sunset date reached)
```

Not allowed:

- `archived` to any other state (create a new repo instead).
- `active` directly to `archived` (must pass through `deprecated`).
- `experimental` directly to `active` (must pass through `beta`).

Removing an entry from `registry.json` is not allowed either; archive it instead.

CI enforces this on every pull request: the `Validate registry.json` job compares the PR's `registry.json` with the base branch's (`python scripts/validate_registry.py --base <file>`) and fails on a removed entry or a status change outside the table above. The table lives in code as `TRANSITIONS` in [`scripts/validate_registry.py`](../scripts/validate_registry.py). For a deliberate exception (correcting a mistaken status, say), put `[lifecycle-override]` in the PR title or body; the violations are then reported as warnings and the PR description should say why.

## Deprecation process

1. Owner opens a PR updating `registry.json` `status` to `deprecated` and adding the `deprecation` object (sunset date, replacement slug if any).
2. PR body announces the sunset date (minimum 6 months out) and the recommended replacement.
3. Owner updates the tool's `README.md` with a deprecation banner at the top.
4. Owner updates the tool's docs site with a deprecation notice.
5. Owner tags a final release note.
6. On the sunset date, owner opens a follow-up PR moving status to `archived`.
7. Owner archives the GitHub repo (Settings > General > Archive).

## Graduation from `beta` to `active`

Requires:

- [ ] A `v1.0.0` tag exists.
- [ ] `tests/` folder exists, meets [testing.md](testing.md) minimum.
- [ ] Docs site is live and renders without errors.
- [ ] No breaking API changes in the last 30 days.
- [ ] `plugin.json`, `site.json`, `mcp-tools.json` all pass schema validation.
- [ ] `registry.json` entry passes the [scope.md](scope.md) review checklist.

A PR updating `status` from `beta` to `active` links to the commit for each checklist item.

## Catalog site behavior

| Status | Display |
| --- | --- |
| `experimental` | Shown, Status column reads "experimental" |
| `beta` | Shown, Status column reads "beta" |
| `active` | Shown, Status column reads "active" |
| `maintenance` | Shown, Status column reads "maintenance" |
| `deprecated` | Shown, Status column reads "deprecated" |
| `archived` | Not shown |

Every shown tool has a table row from the first load; the Status column sorts the tools by status (active, beta, experimental, then the rest).

## Metrics

The aggregate stats (the catalog intro, the `README.md` and `CLAUDE.md` totals, and the GitHub About line) count every tool the catalog shows: every status except `archived`. The same rule decides which repos the fleet About report checks.

The fleet drift check (`--all`) covers every status except `deprecated` and `archived`, the tools still receiving changes.

These sets are defined once, as `STATUSES`, `COUNTED_STATUSES` and `FLEET_LIVE_STATUSES` in [`scripts/validate_registry.py`](../scripts/validate_registry.py); every script imports them.
