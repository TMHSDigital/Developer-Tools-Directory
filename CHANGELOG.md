# Changelog

Notable changes to the Developer Tools Directory meta-repo. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the `VERSION` file ([standards/versioning.md](standards/versioning.md)). Releases up to v1.20.0 are described only in [GitHub Releases](https://github.com/TMHSDigital/Developer-Tools-Directory/releases).

## [Unreleased]

### Added

- Drift-check composite action: a `repos` input for a partial `mode: all` run (a partial run never updates the sticky issue) and a `fail-on` input (#248).
- `drift_check` CLI: opt-in `--workflow-content` check against the current scaffold (#221) and `--placeholders` check for scaffold TODOs left in shipped repos (#251); `--json-output` writes a JSON report alongside another format; `--sticky-best-effort` keeps a failed sticky-issue update from failing the run.
- `registry.schema.json`, generated from the validator and published next to the catalog (#242).
- `scripts/register_tool.py` builds a registry entry from an existing repo (#243).
- `sync_from_registry.py --check` prints a short diff of what drifted (#249).
- Catalog: search matches every word in any order (#240), and an empty state offers a one-click reset (#250).
- Weekly `catalog-refresh.yml` rebuilds the search index and reports GitHub About drift (#241).

### Changed

- Release-doc-sync composite action: the `meta-repo-ref` default follows the caller-pinned `github.action_ref`, falling back to `v1` when no ref is available (#213).
- Release-doc-sync: `changelog-action` can return `updated` with `changed=true` when it dates the existing `Unreleased` heading (#217).

- Drift-check composite action: the checker code comes from the ref the caller pinned in `uses:` (`github.action_ref`), not the floating `v1` tag, so a pin freezes the Python too (#213). With `meta-repo-ref` unset and no ref available it falls back to `v1`, never `main`.
- Drift-check composite action: `mode: self` fails on errors only by default; warnings are reported for review. `mode: all` still fails on warnings (#248).
- Drift-check and release-doc-sync composite actions: the `python-version` default is 3.12.
- `drift-check.yml` runs on the built-in `GITHUB_TOKEN` only; the `DRIFT_CHECK_TOKEN` personal access token is no longer used.
- `sync.yml` and `catalog-refresh.yml` open their PRs with a short-lived GitHub App token (`TMHSDigital Dev-Tools Sync`) instead of the `SYNC_PR_TOKEN` personal access token, so the required checks start on those PRs. Their `GITHUB_TOKEN` drops to `contents: read`.
- Scaffold: generated tool repos bump the version in the PR and `release.yml` only tags (#222); new repos are validated and registered as `experimental` (#226); new mcp-servers use TypeScript 7 and vitest 5 (#256).

### Security

- `v*` tags are protected by a repository ruleset ("release tags"): creating, moving or deleting one is blocked except for deploy keys. `release.yml` pushes tags over SSH with the `RELEASE_TAG_KEY` write deploy key, which no other workflow references (#281).

### Fixed

- Meta `release.yml` resumes a release whose tag was pushed but whose GitHub Release was never created (a run that failed part-way), instead of treating it as released and no-oping on every later run (#287).
- Meta `release.yml` fails, listing the commits, when a `feat:` or `fix:` lands under an already-released `VERSION` (two PRs made the same bump), instead of shipping it in no release (#282).
- Scaffolded tool-repo `release.yml` (cursor-plugin, mcp-server and deployed-service) does the same: when the tag for the current version exists, a `feat:` or `fix:` without `[skip version]` after it fails the run (#282). Existing tool repos pick this up only when their workflows are re-aligned with the template.
- Meta `release.yml`: a final release can follow its prerelease, and prereleases never move the floating tags (#245).
- Drift check: one clone pass per run, and a repo that fails to clone no longer aborts the report (#231); an anonymous clone is tried when the token is rejected (#263); pull-request and partial runs never write the sticky issue (#223); `--fix` uses the in-repo stampers and writes where the checker reads (#224, #225); a `#` comment in a code block no longer ends an example section (#275).
- Search index: a malformed `mcp-tools.json`, or one whose entries have no name, no longer aborts or corrupts the fleet refresh (#270, #273); a refresh keeps the sync check clean (#237).
- Registry: tool counts corrected and checked against the repos weekly (#228); `npm` must name a package after `@tmhs/` (#276).
- release-doc-sync: dates the scaffold's `Unreleased` heading on first release (#217) and rewrites a version that ends a sentence (#274).
- Bundled Inter and JetBrains Mono fonts ship their SIL OFL license texts (#265).
