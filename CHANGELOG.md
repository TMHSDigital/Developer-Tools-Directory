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
- Weekly `catalog-refresh.yml` rebuilds the search index and reports GitHub About drift (#241); it now also writes registry count fixes into its bot PR (#321) and prints the `gh repo edit` commands that fix About drift (`check_fleet_about.py --commands`, #362).
- `drift_check` CLI: `--gh-annotations` (file annotations per finding; the composite action passes it, #363), `--snapshot-deadline` (#307), and an opt-in, local-only `--fix-workflows` that writes the scaffold render for missing or stale workflows and keeps the repo's pins (#322).
- release-doc-sync: `--dry-run` (and a `dry-run` action input) prints the rewrite as a diff and writes nothing (#364).
- Registry: optional `deprecation: {sunset, replacement}` for deprecated entries, shown on the muted card (#361); `validate_registry.py --base` enforces the lifecycle transition table and blocks entry removal on pull requests, with `[lifecycle-override]` as the opt-out (#320).
- Catalog: filter by type and category together (`?type=`; old `?cat=cursor-plugin|mcp-server` links still work) (#319).
- Scaffold: generated `validate.yml` and `ci.yml` have a PR-time `version-bump-check` job (#303), and both release templates resume a tag that has no GitHub Release (#302).

### Changed

- Drift-check composite action: the checker code comes from the ref the caller pinned in `uses:` (`github.action_ref`), not the floating `v1` tag, so a pin freezes the Python too (#213). With `meta-repo-ref` unset and no ref available it falls back to `v1`, never `main`.
- Drift-check composite action: `mode: self` fails on errors only by default; warnings are reported for review. `mode: all` still fails on warnings (#248).
- Drift-check and release-doc-sync composite actions: the `python-version` default is 3.12.
- `drift-check.yml` runs on the built-in `GITHUB_TOKEN` only; the `DRIFT_CHECK_TOKEN` personal access token is no longer used.
- `sync.yml` and `catalog-refresh.yml` open their PRs with a short-lived GitHub App token (`TMHSDigital Dev-Tools Sync`) instead of the `SYNC_PR_TOKEN` personal access token, so the required checks start on those PRs. Their `GITHUB_TOKEN` drops to `contents: read`.
- Scaffold: generated tool repos bump the version in the PR and `release.yml` only tags (#222); new repos are validated and registered as `experimental` (#226); new mcp-servers use TypeScript 7 and vitest 5 (#256).
- release-doc-sync composite action: `sync.py` also comes from the `uses:` ref (`github.action_ref`), not the floating `v1` tag (#213). `changelog-action` can now be `updated` (with `changed=true`) when an `Unreleased` heading for the new version is dated (#217) (#357).
- release-doc-sync: every tool error (bad arguments, unreadable or non-UTF-8 docs) exits 2, which the action fails on; before, Python's exit 1 read as "changed" (#152). `--date` must be `YYYY-MM-DD` (#332).
- Drift check: tool errors (bad STANDARDS_VERSION, malformed registry, crashes) exit 2, not 1 (#300); a run where every clone fails still writes a summary of the causes (#305); `skip_checks` names are validated (#348); the composite action no longer installs Python packages (#351); pull-request runs of the meta workflow fail on errors only (#325).
- Scaffold: generated SECURITY.md and Code of Conduct send reports to the repo's private advisory form (#310); `--license apache-2.0` writes the full license text (#311); generated jobs set `timeout-minutes` (#324); `publish.yml` builds the release tag and uses OIDC only (#327, #347).
- CI: the VERSION-bump gate diffs from the merge base (#299); CodeQL also analyzes the workflows and the catalog script (#326); the safety scan covers every tracked text file and checks PR commit addresses (#342); ruff is pinned in `requirements-test.txt` (#352).
- Internals: shared `scripts/fleet_repo.py` helpers and one scaffold module name (#316); one frontmatter splitter for the drift checker and the site builder (#317); one registry-entry builder (#360); findings carry a machine-readable `code` (#359).
- Catalog redesign: the landing page (hero, counters, chips, card grid) is replaced by an index. One search field, a sortable tools table with an install command per tool, and a capability view that lists matching skills, rules and MCP tools grouped by tool; stack links filter both. Works without JavaScript. Editorial look with light and dark themes (#385, #386).
- Fleet site template: the same Editorial look, install section first and open, dense skill/rule/MCP tool rows, no hero image or counters; the site.json `accent` tints links only, and `accentLight`/`heroGradient*` are ignored and no longer scaffolded (#382, #386).
- One shared token file, `site-template/editorial-tokens.css`, for the catalog and fleet sites; `site-template/tokens.css` is removed (#385).
- Bundled fonts are subset to Latin, from about 433 KB to about 120 KB (#384).
- Scaffold: one release workflow template for every repo type; the meta repo's feat/fix rule lives in `scripts/feat_fix_commits.py`, used by `validate.yml` and `release.yml` (#383).
- Drift-check composite action runs the checker with `python -m scripts.drift_check.cli`; fleet rules are counted as `.mdc` files everywhere (#386).
- Release, registry sync and catalog refresh jobs run from `main` only, including manual runs; the scaffold's mcp-server release workflow accepts only a MAJOR.MINOR.PATCH version and passes it to scripts through `env:`; the drift report issue is only updated when opened by GitHub Actions or the repository owner (`DRIFT_CHECK_STICKY_AUTHORS` adds accounts) (#381).

### Security

- `v*` tags are protected by a repository ruleset ("release tags"): creating, moving or deleting one is blocked except for deploy keys. `release.yml` pushes tags over SSH with the `RELEASE_TAG_KEY` write deploy key, which no other workflow references (#281).

### Fixed

- `sync_from_registry.py` stops with an error naming the file when `docs/search-index.json` exists but cannot be parsed, instead of treating it as empty and rewriting it with empty skill, rule and tool lists (#163).
- `drift_check` CLI: with no `--config`, the default config is read from the meta repo's `standards/`, not from the current directory, so a local run from a tool repo applies the same rules as CI; a missing config is now a warning (#153).
- Meta `release.yml` resumes a release whose tag was pushed but whose GitHub Release was never created (a run that failed part-way), instead of treating it as released and no-oping on every later run (#287).
- Meta `release.yml` fails, listing the commits, when a `feat:` or `fix:` lands under an already-released `VERSION` (two PRs made the same bump), instead of shipping it in no release (#282).
- Scaffolded tool-repo `release.yml` (cursor-plugin, mcp-server and deployed-service) does the same: when the tag for the current version exists, a `feat:` or `fix:` without `[skip version]` after it fails the run (#282). Existing tool repos pick this up only when their workflows are re-aligned with the template.
- Meta `release.yml`: a final release can follow its prerelease, and prereleases never move the floating tags (#245).
- Drift check: one clone pass per run, and a repo that fails to clone no longer aborts the report (#231); an anonymous clone is tried when the token is rejected (#263); pull-request and partial runs never write the sticky issue (#223); `--fix` uses the in-repo stampers and writes where the checker reads (#224, #225); a `#` comment in a code block no longer ends an example section (#275).
- Search index: a malformed `mcp-tools.json`, or one whose entries have no name, no longer aborts or corrupts the fleet refresh (#270, #273); a refresh keeps the sync check clean (#237).
- Registry: tool counts corrected and checked against the repos weekly (#228); `npm` must name a package after `@tmhs/` (#276).
- release-doc-sync: dates the scaffold's `Unreleased` heading on first release (#217) and rewrites a version that ends a sentence (#274).
- Bundled Inter and JetBrains Mono fonts ship their SIL OFL license texts (#265).
- Fleet site builder: a UTF-8 BOM no longer hides frontmatter or breaks JSON (#309); malformed JSON names the file (#329); descriptions end at a word boundary, names keep acronyms, categories sort case-insensitively (#330); the changelog no longer repeats a section and rules keep their globs (#158).
- Fleet counts: `--check-counts` exits 2 and names the repos it could not clone instead of passing with nothing compared (#306).
- Drift check: one stalled clone no longer uses up the job (no anonymous retry after a timeout, shorter timeout, overall deadline) (#307); multi-line errors stay in one report row (#334); the placeholders check honors `skip_checks` and pragmas (#336); YAML block-list and commented `drift-ignore` pragmas parse (#338); an issues token alone can update the sticky issue (#339).
- Scaffold: a prerelease meta `VERSION` no longer stops the scaffold (#301); accented names fold to ASCII slugs (#333); the README count check no longer matches a suffix (#337).
- Windows: every `gh`/`git` subprocess decodes UTF-8, so `register_tool.py` no longer writes garbled descriptions (#308).
- Catalog: "1 MCP tool" and consistent thousands separators (#331); kebab-case and snake_case queries match (#335); an entry without `category` gets the default chip (#340); README and CLAUDE.md tables skip archived tools and escape `|` (#341); the registry rejects unknown fields (#349).
- GitHub CLI failures in `check_fleet_about.py` and `register_tool.py` show their cause (#328).
