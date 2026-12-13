# AGENTS.md

This file tells AI coding agents how the Developer Tools Directory repo works and how to contribute correctly.

**Catalog site:** https://tmhsdigital.github.io/Developer-Tools-Directory/ (auto-deployed on push to main)

## Repository overview

This is a **meta-repository** -- it does not contain a Cursor plugin or MCP server itself. It catalogs, standardizes, and scaffolds other TMHSDigital developer tool repos. It contains:

- **`registry.json`** -- single source of truth for all tool repos. README, CLAUDE.md, and the catalog site's embedded registry are generated from it by `scripts/sync_from_registry.py`.
- **`standards/`** -- Markdown docs defining conventions for folder structure, CI/CD, plugin manifests, GitHub Pages, commits, README format, AGENTS.md format, versioning, release-doc-sync, testing, skills, rules, MCP servers, security, licensing, scope, lifecycle, and writing style.
- **`scaffold/`** -- Python repo generator (`create-tool.py`) with Jinja2 templates that produce a fully standards-compliant new tool repo.
- **`scripts/`** -- automation utilities. `sync_from_registry.py` regenerates all derived artifacts from `registry.json`.
- **`site-template/`** -- shared GitHub Pages build system for tool repos. `build_site.py` reads `.cursor-plugin/plugin.json`, `site.json`, `skills/`, `rules/`, and `mcp-tools.json` from a tool repo and renders `docs/index.html` via `template.html.j2`. Self-hosts Inter and JetBrains Mono fonts. Tool repos clone this directory in CI and run the build script at deploy time.
- **`docs/`** -- static GitHub Pages catalog site (vanilla HTML/CSS/JS, no build step). Embeds the registry, the pre-rendered tools table and the search index; fetches nothing at runtime.
- **`assets/`** -- logo image.
- **`.github/workflows/`** -- CI/CD for this repo. See [`.github/workflows/README.md`](.github/workflows/README.md) for the action-pinning convention and the full list.

## Branching and commit model

- **Single branch**: `main` only. No develop/release branches.
- **All changes land via pull request.** `main` is protected by an active ruleset (`main protection`) that blocks direct pushes, force pushes, and branch deletion for every contributor including the repo owner. No bypass actors are configured.
- **Squash merge only.** Other merge methods are blocked by the ruleset.
- **Zero required approvals** (solo-maintainer repo), but all required status checks must pass before a PR can be merged.
- **Conventional commits** are required:
  - `feat:` -- new tool added to registry, new standard doc, new scaffold template
  - `fix:` -- corrections to existing content
  - `chore:` -- dependency updates, CI changes
  - `docs:` -- documentation-only changes
- Commit messages should be concise and describe the "why", not the "what".

### Required status checks (ruleset-enforced on `main`)

Every PR must pass these 8 checks before it can be merged:

- `Validate registry.json`
- `Validate docs site`
- `Validate scaffold`
- `Registry sync check`
- `Public-repo safety scan`
- `feat/fix commits require VERSION bump`
- `CodeQL`
- `Run drift_check tests` (aggregates the Python 3.11/3.12/3.13 test matrix)

`release.yml`'s `Check VERSION vs latest tag` is a post-merge guard that only runs on push to `main`, so it is deliberately not in the required-contexts list (including it would permanently block every PR).

## CI/CD workflows

### `validate.yml` (runs on PR and push to main)

Jobs:
- `validate-registry`: `registry.json` is valid JSON and passes `scripts/validate_registry.py`
- `validate-docs`: `scripts/check_docs_site.py` checks `docs/index.html` (required elements, embedded JSON, one row and detail row per shown tool, no cross-origin resources, `node --check` on the inline scripts)
- `validate-scaffold`: the scaffold compiles, renders both repo types with `--no-register`, and the output passes born-green checks (including a real build of the generated mcp-server)
- `sync-check`: `python scripts/sync_from_registry.py --check`
- `safety-scan`: business email, local paths in tracked files, unsafe DOM sinks, credential file names, and a gitleaks content scan
- `version-bump-check` (PRs only): `feat:`/`fix:` changes must bump `VERSION` unless `[skip version]` is used
- `test-matrix` and `test-drift-check`: the pytest suite on Python 3.11, 3.12 and 3.13

### `pages.yml` (runs on push to main when docs/, assets/, or registry.json change)

1. Publishes `registry.json` and `registry.schema.json` next to the catalog (for other consumers; the page itself embeds its data)
2. Copies `assets/` into `docs/assets/`
3. Uploads `docs/` as a Pages artifact
4. Deploys to GitHub Pages via `actions/deploy-pages`

### `release.yml` (runs on every push to main)

1. `check-version` reads `VERSION` at the repo root and compares it with the latest git tag
2. If they match, the workflow exits cleanly - no release needed
3. If `VERSION` is ahead, `release` creates annotated tag `v<VERSION>`, pushes it, and creates a GitHub Release
4. Release notes come from release-drafter's current draft body when available, else from the commit log since the previous tag
5. If `VERSION` is lower than the latest tag, the workflow fails with a clear error

`VERSION` is the single source of truth for the meta-repo version. Bump it in the same PR that lands a feature or fix. Conventional commit prefixes are still used for commit messages, but they no longer drive version bumps. The `version-bump-check` job in `validate.yml` enforces that any `feat:` or `fix:` commit also bumps `VERSION` (opt out with `[skip version]` in the commit subject or body for workflow-only changes).

Note: tool repos follow the same bump-in-the-PR idea, but keep the version in their manifest (`.cursor-plugin/plugin.json` or `package.json`) instead of a `VERSION` file, and their `release.yml` only tags. See `standards/versioning.md` for the tool-repo rules.

Has a concurrency guard -- only one release can run at a time.

The repo About section (description, homepage, topics) is updated locally, not in CI. The `GITHUB_TOKEN` does not have `administration:write` and storing a PAT with that scope is an avoidable supply-chain risk. Instead:

```
python scripts/sync_from_registry.py --about
```

This prints the exact `gh repo edit ...` command. Review and run it locally.

### `release-drafter.yml` (runs on push to main)

Auto-drafts release notes from merged PR titles/labels. Config in `.github/release-drafter.yml` defines categories (Features, Standards, Scaffold, Bug Fixes, Documentation, CI / Infrastructure) and version resolution rules.

### `stale.yml` (weekly on Sunday midnight UTC)

Marks and closes inactive issues and PRs, in separate jobs. Issues: 60-day stale / 14-day close, exempt `pinned`, `security`, `enhancement`. PRs: 30-day stale / 14-day close, exempt `pinned`, `security` and Dependabot's labels (`dependencies`, `github_actions`, `python`), because a closed Dependabot PR is not re-proposed.

### `codeql.yml` (push/PR to main + weekly Monday 06:00 UTC)

Runs GitHub CodeQL security scanning for Python code.

### `dependency-review.yml` (runs on PRs to main)

Audits new dependencies for known vulnerabilities. Comments a summary in the PR. Fails on high severity.

### `label-sync.yml` (runs on PR open/sync)

Auto-labels PRs by changed file paths: `standards/` -> standards, `scaffold/` -> scaffold, `docs/` -> documentation, `registry.json` -> registry, `.github/` -> ci.

### `drift-check.yml` (push to main on checker/standards changes, weekly Monday 13:00 UTC, PRs, dispatch)

Runs the fleet drift checker (`scripts/drift_check/`, via the `.github/actions/drift-check` composite action) against every live registry repo and keeps the "Ecosystem drift report (live)" issue up to date. Pull-request runs and dispatches limited to some repos never touch that issue. Runs on the built-in `GITHUB_TOKEN` only; no PAT (see `docs/drift-check-token-setup.md`).

### `fleet-counts.yml` (weekly Monday 14:00 UTC, dispatch)

Clones every registry repo and fails when the `skills`/`rules`/`mcpTools` counts in `registry.json` drift (`site-template/aggregate_search.py --check-counts`).

### `catalog-refresh.yml` (weekly Monday 15:00 UTC, dispatch)

Rebuilds `docs/search-index.json` (and the copy embedded in `docs/index.html`) from fresh clones with `site-template/aggregate_search.py --clone`, re-runs the sync, and opens a PR when anything changed (with the same sync app token as `sync.yml`). A second, report-only job writes `scripts/check_fleet_about.py` output (GitHub About drift) to the run summary.

### `sync.yml` (push to main when `registry.json` changes)

Regenerates derived artifacts and opens a PR with `peter-evans/create-pull-request`.

## Key files and what they do

### `registry.json`

Array of tool objects. Required fields per entry:

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Display name |
| `repo` | string | `Owner/RepoName` |
| `slug` | string | Kebab-case identifier |
| `description` | string | One-line summary |
| `type` | string | `cursor-plugin` or `mcp-server` |
| `homepage` | string | Docs site URL, https only; required unless `pagesType` is `none` |
| `skills` | int | Number of skills |
| `rules` | int | Number of rules |
| `mcpTools` | int | Number of MCP tools |
| `extras` | object | Optional extra counts (snippets, templates, natives, events) |
| `npm` | string | Optional. npm package name in the `@tmhs/` scope; required for mcp-server entries except experimental ones and the deployed-service archetype |
| `category` | string | Optional. Catalog stack link; one of the `CATEGORIES` keys in `scripts/validate_registry.py` |
| `archetype` | string | Optional. `deployed-service` for an mcp-server with no npm package (must omit `npm`) |
| `topics` | string[] | Discovery tags |
| `status` | string | `experimental`, `beta`, `active`, `maintenance`, `deprecated`, or `archived` (see [`standards/lifecycle.md`](standards/lifecycle.md)) |
| `language` | string | Primary language |
| `license` | string | One of `CC-BY-NC-ND-4.0`, `CC-BY-NC-ND-4.0 AND MIT`, `MIT`, `Apache-2.0` |
| `pagesType` | string | `static`, `mkdocs`, or `none` |
| `hasCI` | bool | Whether the repo has CI workflows |

There is intentionally no per-tool `version` field. Tool repos release often (any PR can bump the version), so a catalog-pinned version re-stales on each tool's next release (and is never rendered anywhere - the sync generator and docs site ignore it). The catalog tracks tools by repo and homepage. Do not reintroduce it.

### `docs/index.html`

The catalog site. It embeds the registry data and the search index in `<script type="application/json">` blocks and fetches nothing at runtime. The embedded copy is regenerated from `registry.json` by `scripts/sync_from_registry.py`. Do not edit the embedded block by hand.

### `scripts/sync_from_registry.py`

Pure-stdlib Python script that regenerates every derived artifact from `registry.json`:

- `README.md` tools table (between `<!-- registry:tools:start -->` / `<!-- registry:tools:end -->`)
- `README.md` tool descriptions (between `<!-- registry:descriptions:start -->` / `<!-- registry:descriptions:end -->`)
- `README.md` aggregate stats (between `<!-- registry:stats:start -->` / `<!-- registry:stats:end -->`)
- `CLAUDE.md` cataloged tools and totals (same markers)
- `docs/index.html`: embedded registry JSON, pre-rendered tools table rows (with derived install text), stack links and intro counts, the embedded search index, footer version, the standards list, and the Editorial tokens copied from `site-template/editorial-tokens.css`
- `docs/search-index.json`, `docs/robots.txt`, `docs/sitemap.xml`

Modes:
- `python scripts/sync_from_registry.py` - rewrite artifacts in place
- `python scripts/sync_from_registry.py --check` - exit 1 if anything would change; used by CI (`sync-check` job in `validate.yml`)
- `python scripts/sync_from_registry.py --about` - print the `gh repo edit` command to update the GitHub About section; run locally

### `scaffold/create-tool.py`

Thin CLI over `scaffold/generator.py` (`generate_repo`), which renders the Jinja2 templates in `scaffold/templates/`. Run `python scaffold/create-tool.py --help` for every flag: `--name`, `--slug`, `--description`, `--type`, `--mcp-server`, `--deployed-service`, `--skills`, `--rules`, `--license`, `--output`, `--author-name`, `--author-email`, `--status`, `--category`, `--topics`, `--no-register`, `--registry-root`. Registration is on by default: without `--no-register` it validates the entry, appends it to `registry.json`, and regenerates the derived files.

### `scripts/drift_check/` and `scripts/release_doc_sync/`

The fleet drift checker (version signals against `STANDARDS_VERSION`, required refs and workflows, broken standards links, stale counts, opt-in workflow content) and the release-doc sync used by older tool-repo release workflows. Tool repos run them through the composite actions in `.github/actions/`, pinned by tag.

### `standards/`

Pure documentation -- no code. Each file documents a convention derived from analyzing existing TMHSDigital tool repos (CFX, Docker, Steam, Home Lab, etc.).

## Adding a new tool to the registry

1. Add an entry to `registry.json` following the schema above.
2. Run `python scripts/sync_from_registry.py` to regenerate README, CLAUDE.md, and the embedded registry in `docs/index.html`.
3. Run `python scripts/sync_from_registry.py --check` to confirm clean.
4. Commit with `feat:` prefix and `git commit -s` (DCO sign-off required).
5. Locally, run `python scripts/sync_from_registry.py --about` and execute the printed `gh repo edit` command to refresh the GitHub About section.

## Adding or updating a standard

1. Edit or create the file in `standards/`
2. If new, add a row to the standards table in `README.md` and in `standards/README.md`
3. If the standard affects the scaffold output, update the corresponding `.j2` template in `scaffold/templates/`
4. Use `docs:` commit prefix for docs-only changes, `feat:` if adding a new standard

## Updating the scaffold

1. Edit templates in `scaffold/templates/`
2. If adding a new template file, add a `write_file()` call for it in `_render_repo` in `scaffold/generator.py` (see "When editing scaffold/" below)
3. Test with: `python scaffold/create-tool.py --name "Test" --description "Test" --mcp-server --skills 2 --rules 1 --no-register --output ../scaffold-test` (without `--no-register` it adds a "Test" entry to `registry.json`)
4. CI runs a dry-run test on every push

## When editing registry.json

- Every entry requires all fields listed in the schema table above. CI validates this on every push and PR.
- `type` must be exactly `cursor-plugin` or `mcp-server`. No other values are accepted.
- `skills`, `rules`, and `mcpTools` must be integers, not strings.
- `status` must be one of the six lifecycle values; see [`standards/lifecycle.md`](standards/lifecycle.md).
- After adding or modifying an entry, run `python scripts/sync_from_registry.py` to regenerate every derived artifact. Do not edit those artifacts by hand - the `sync-check` CI job blocks PRs that drift.
- Use `feat:` commit prefix when adding a new tool, `fix:` when correcting existing entries.

## When editing standards/

- Standards are pure Markdown documentation. They contain no executable code.
- Each standard should have an H1 title, a brief overview paragraph, and H2 sections for major topics.
- Write for public readership. Do not reference internal repos, private URLs, or credentials.
- No em dashes or en dashes - use hyphens or rewrite. See [`standards/writing-style.md`](standards/writing-style.md) for the full prose conventions.
- If adding a new standard document:
  1. Create the `.md` file in `standards/`
  2. Add a row to the table in `standards/README.md`
  3. Add a row to the Standards table in the main `README.md`
- If a standard change affects what the scaffold should generate, update the corresponding `.j2` template in `scaffold/templates/` to match.
- Use `docs:` commit prefix for edits, `feat:` for entirely new standards.

## When editing scaffold/

- The generation logic is in `scaffold/generator.py` (`create-tool.py` is a thin CLI over it). It uses a Jinja2 `Environment` with `FileSystemLoader` pointed at `scaffold/templates/`; action pins come from the single `ACTION_PINS` table there.
- Templates use the `.j2` extension. Context variables (`build_context`): `name`, `slug`, `description`, `type`, `has_mcp`, `skills`, `rules`, `skill_count`, `rule_count`, `license_spdx`, `license_key`, `author_name`, `author_email`, `repo_owner`, `repo_name`, `standards_version`, `meta_major`, `meta_minor`, `meta_patch`, `meta_version`, `year`, `deployed_service`.
- If adding a new template file:
  1. Create the `.j2` file in `scaffold/templates/` (or a subdirectory for MCP server templates)
  2. Add a `write_file()` call in `_render_repo` in `scaffold/generator.py` to render and write it
  3. If the file is conditional (MCP-only, one repo type, deployed-service), wrap the call in the matching `if`
- Always test changes locally before committing:
  ```
  python scaffold/create-tool.py --name "Test" --description "Test" --mcp-server --skills 2 --rules 1 --no-register --output ../scaffold-test
  ```
- CI runs a scaffold dry-run test on every push. If you add a new required file, add a `test -f` check to the `validate.yml` scaffold test step.
- The `LICENSE.j2` template has conditional logic for MIT, Apache-2.0, and CC-BY-NC-ND-4.0. If adding a new license option, update both the template and the `LICENSE_FILES`/`SPDX` dicts in `scaffold/generator.py` (and `VALID_LICENSES` in `scripts/validate_registry.py`).

## When editing site-template/

- `site-template/build_site.py` is the build script that generates GitHub Pages sites for tool repos. It reads data from the tool repo and renders HTML via `template.html.j2`.
- `site-template/template.html.j2` is a Jinja2 template producing a single-page site with: sticky nav, hero with animated stats, collapsible MCP tool categories, search/filter, back-to-top, toast copy feedback, and mobile hamburger nav.
- `site-template/fonts/` contains self-hosted Inter (400/500/700) and JetBrains Mono (400) woff2 files.
- `site-template/SETUP-PROMPT.md` is a copy-paste prompt for applying the template to a new tool repo.
- Tool repos consume this template via their `pages.yml` workflow, which clones Developer-Tools-Directory with sparse checkout and runs `build_site.py --repo-root . --out docs`.
- Data sources in each tool repo: `.cursor-plugin/plugin.json` (metadata), `site.json` (branding/colors), `skills/*/SKILL.md` (parsed for name/description via frontmatter), `rules/*.mdc` (parsed for name/scope/description), `mcp-tools.json` (manually maintained tool list).
- Changes to the template or build script affect all tool repos on their next deploy. Test locally before pushing:
  ```
  python site-template/build_site.py --repo-root /path/to/tool-repo --out /path/to/tool-repo/docs
  ```

## When editing docs/ (catalog site)

- `docs/index.html` is the single-page catalog site. It embeds a copy of `registry.json` inside a `<script type="application/json" id="registry-data">` tag; the page reads only that embedded copy and never fetches `registry.json`.
- All CSS and JS are inline in `docs/index.html`; there is no separate stylesheet or script file. The inline script fetches nothing: it adds sorting, search with the capability view, stack filtering, row detail, copy buttons and URL state on top of the table that `sync_from_registry.py` pre-renders, using the embedded search index.
- Never edit the generated regions by hand (`registry:rows`, `registry:stacks`, `registry:standards`, `editorial-tokens`, the embedded JSON blocks, intro counts); change `registry.json` and run `python scripts/sync_from_registry.py`.
- **No external CDN dependencies.** The site must work fully offline except for badge images. No jQuery, no Bootstrap, no Google Fonts.
- The `pages.yml` workflow copies `registry.json` and `assets/` into `docs/` at deploy time (the published `registry.json` is for other consumers; the page does not load it). You do not need to manually place these files in `docs/`.
- When testing locally, open `docs/index.html` directly in a browser. All its data is embedded, so it behaves the same from disk as on GitHub Pages.
- Do not use `innerHTML` or `eval` with registry data. Use `textContent` for any user-facing text to prevent XSS.

## When editing workflows

- **`validate.yml`** runs on PR and push to main. Jobs: registry validation, docs site structure checks (`scripts/check_docs_site.py`), scaffold render and born-green checks, registry sync-check, public-repo safety scan (business email, local paths, unsafe DOM sinks, credential file names, gitleaks content scan), the PR-only `version-bump-check`, and the pytest matrix (`test-matrix`, aggregated by `test-drift-check`). Keep checks fast - avoid installing unnecessary dependencies.
- **`sync.yml`** runs on push to main when `registry.json` changes. Regenerates derived artifacts and opens a PR via `peter-evans/create-pull-request` rather than pushing directly. It opens the PR with a short-lived token from the `TMHSDigital Dev-Tools Sync` GitHub App (`vars.SYNC_APP_CLIENT_ID` and `secrets.SYNC_APP_PRIVATE_KEY`, minted by `actions/create-github-app-token`), because a PR opened with `GITHUB_TOKEN` does not start the required checks. See `.github/workflows/README.md` ("Bot pull requests").
- **`pages.yml`** deploys to GitHub Pages on push to main when `docs/`, `assets/`, or `registry.json` change. It copies `registry.json` into `docs/` and `assets/` into `docs/assets/` before uploading. Uses `actions/deploy-pages`.
- **`release.yml`** creates a GitHub release on every push to main when `VERSION` is ahead of the latest git tag (there is no path filter; a merge that does not bump `VERSION` is a no-op). Version is read from the `VERSION` file at the repo root; release notes come from release-drafter's draft body or the commit log since the previous tag. `validate.yml`'s `version-bump-check` ensures `feat:` and `fix:` commits come with a `VERSION` bump (opt out with `[skip version]`). Has a concurrency guard - only one release can run at a time. The repo About section is updated locally via `python scripts/sync_from_registry.py --about`, never by this workflow.
- **`release-drafter.yml`** auto-drafts release notes from merged PR titles/labels. Config is in `.github/release-drafter.yml`. Categories: Features, Standards, Scaffold, Bug Fixes, Documentation, CI / Infrastructure. PR labels come from `label-sync.yml` (changed file paths); the drafter runs only on pushes to main.
- **`stale.yml`** runs weekly (Sunday midnight UTC). Issues: 60-day stale, 14-day close, exempt `pinned`, `security`, `enhancement`. PRs: 30-day stale, 14-day close, exempt `pinned`, `security`, `dependencies`, `github_actions`, `python`.
- **`codeql.yml`** runs Python security scanning on push/PR to main and weekly (Monday 06:00 UTC). Uses `github/codeql-action` v4.
- **`drift-check.yml`**, **`fleet-counts.yml`** and **`catalog-refresh.yml`**: see "CI/CD workflows" above.
- **`dependency-review.yml`** runs on PRs to main. Audits new dependencies and comments a summary in the PR. Fails on `high` severity vulnerabilities.
- **`label-sync.yml`** runs on PR open/sync. Labels PRs based on changed paths: `standards/` -> standards, `scaffold/` -> scaffold, `docs/` -> documentation, `registry.json` -> registry, `.github/` -> ci.

## Code conventions

- No hardcoded credentials, business emails, or local filesystem paths anywhere. The safety-scan CI job blocks these.
- No em dashes or en dashes - use hyphens or rewrite. See [`standards/writing-style.md`](standards/writing-style.md).
- `registry.json` must be valid JSON at all times - CI enforces this.
- Derived artifacts (README tables, CLAUDE.md tables, docs embedded registry) are generated by `scripts/sync_from_registry.py`. Never edit them by hand.
- The catalog site uses no external CDN dependencies and no `innerHTML`/`eval` on registry data.
- Conventional commits are required (`feat:`, `fix:`, `chore:`, `docs:`), with a `Signed-off-by:` trailer (DCO; see [`CONTRIBUTING.md`](CONTRIBUTING.md)).
- Single branch: `main` only.

## Branch protection (active)

`main` is protected by a GitHub ruleset named `main protection`. Current configuration:

- **Enforcement:** active, target is the default branch, bypass actors list is empty (applies to the repo owner as well).
- **Pull request required:** 0 approving reviews, squash-merge only, other merge methods blocked.
- **Required status checks:** `Validate registry.json`, `Validate docs site`, `Validate scaffold`, `Registry sync check`, `Public-repo safety scan`, `feat/fix commits require VERSION bump`, `CodeQL`, `Run drift_check tests`.
- **Force pushes blocked** (`non_fast_forward` rule).
- **Branch deletion blocked** (`deletion` rule).
- **DCO sign-off** (`Signed-off-by:`) is not enforced by any status check or app; the maintainer checks it at review.

Agents must branch, push, and open a PR even for single-file edits. Direct pushes to `main` will be rejected by the ruleset.

Ruleset configuration lives in repo settings, not in git history. Verify the current state with:

```
gh api repos/TMHSDigital/Developer-Tools-Directory/rulesets
gh api repos/TMHSDigital/Developer-Tools-Directory/rulesets/<id>
```

## Dependencies

Runtime: `Jinja2` (in `requirements.txt`) for the scaffold and site template. Tests: `pytest`, `PyYAML` and `Jinja2` (in `requirements-test.txt`; run with `pip install -r requirements-test.txt && python -m pytest`). The sync script, validator and drift checker are pure stdlib. The docs site has zero runtime dependencies.

`STANDARDS_VERSION` is the version of the standards tool repos align with (their `standards-version` markers are drift-checked against it); bump it only when the standards surface changes. `VERSION` is the meta-repo's own release version.

## License

Outbound: CC-BY-NC-ND-4.0. Inbound: DCO + broader grant (see [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`standards/licensing.md`](standards/licensing.md)).
