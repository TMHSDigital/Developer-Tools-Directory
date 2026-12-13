# Workflows

CI/CD for the Developer Tools Directory meta-repo. See [`standards/ci-cd.md`](../../standards/ci-cd.md) for the ecosystem-wide standard that applies to tool repos.

## Files

| File | Trigger | Purpose |
|------|---------|---------|
| `validate.yml` | PR and push to main | Registry schema, docs site structure, scaffold dry-run, sync-check, safety scan, version-bump-check, ruff and the pytest matrix (required check `Run drift_check tests`) |
| `sync.yml` | Push to main (registry.json changes), manual | Regenerate derived artifacts and open a PR |
| `pages.yml` | Push to main (docs/, assets/, registry.json changes) | Deploy catalog site to GitHub Pages |
| `release.yml` | Every push to main, manual | Release when `VERSION` is ahead of latest tag; no-op if equal (fail if a feat/fix landed after that tag); fail if lower. Pushes tags over SSH with the `RELEASE_TAG_KEY` deploy key, the only bypass of the `release tags` ruleset on `v*` |
| `drift-check.yml` | Push to main (checker or standards changes), PRs, weekly schedule, manual | Run the fleet drift checker via the composite action and keep the sticky drift report issue current |
| `fleet-counts.yml` | Weekly schedule, manual | Fail when registry skill/rule/MCP-tool counts drift from the tool repos |
| `release-drafter.yml` | Push to main | Draft release notes from merged PRs (labels from `label-sync.yml`) |
| `catalog-refresh.yml` | Weekly schedule, manual | Rebuild the search index from fresh clones and open a PR when it changed; report GitHub About drift in the run summary |
| `stale.yml` | Weekly schedule | Mark and close inactive issues and PRs |
| `codeql.yml` | Push/PR to main and weekly schedule | CodeQL security scanning |
| `dependency-review.yml` | PR to main | Audit new dependencies |
| `label-sync.yml` | PR open/sync | Auto-label PRs by changed paths |

## Composite actions

Tool repos consume two composite actions from this repo, pinned to a release tag (`@v1` or `@v1.MINOR`), never `@main`:

| Action | Used by | Purpose |
|--------|---------|---------|
| `.github/actions/drift-check` | tool repos (`mode: self`) and `drift-check.yml` (`mode: all`) | Run `scripts/drift_check`, write the summary, optionally update the sticky issue |
| `.github/actions/release-doc-sync` | tool-repo `release.yml` | Align CHANGELOG, CLAUDE.md and ROADMAP with the released version (`standards/release-doc-sync.md`) |

Both check out the checker code at the same ref as the `uses:` pin unless `meta-repo-ref` is set.

## Action pinning convention

Third-party actions are pinned by full commit SHA, with the version tag in a comment:

```yaml
- uses: peter-evans/create-pull-request@3ffccacd46053766916f087ce41d627c0b8cf2d1 # v8.1.3
```

First-party GitHub actions (`actions/`, `github/`) may use a major-version tag:

```yaml
- uses: actions/checkout@v7
- uses: actions/setup-python@v7
```

Rationale: tags are mutable and can be retargeted to a malicious commit. SHAs are immutable. GitHub-owned actions are exempt because GitHub's own security model protects them.

## Permissions

Every workflow has `permissions: {}` at the top level. Jobs grant only what they need, explicitly:

```yaml
permissions: {}

jobs:
  my-job:
    permissions:
      contents: read
      pull-requests: write
```

Never use `permissions: write-all`.

## Bot pull requests (sync app)

`sync.yml` and `catalog-refresh.yml` open their PRs with a GitHub App installation token, not a personal access token. GitHub does not start `pull_request` workflows for PRs created with the default `GITHUB_TOKEN`, so the required checks would never run on those PRs; an app token does start them.

- **App:** `TMHSDigital Dev-Tools Sync`, owned by TMHSDigital, installable only on this account, installed on this repo. Repository permissions: Contents read/write, Pull requests read/write (Metadata read is implied). No webhook.
- **Repo variable `SYNC_APP_CLIENT_ID`:** the app's client ID (not a secret).
- **Repo secret `SYNC_APP_PRIVATE_KEY`:** a private key generated on the app's settings page (the full PEM).
- Each run mints a short-lived token with `actions/create-github-app-token` (SHA-pinned), scoped to this repository with only `contents: write` and `pull-requests: write`, and revoked when the job ends. The job's own `GITHUB_TOKEN` keeps only `contents: read` for the checkout.
- If the key or the installation is missing, the "Mint sync app token" step fails, so the run goes red rather than opening a PR that cannot be merged. It only runs when there is something to sync.

Rotate the key by generating a new one on the app's settings page, replacing `SYNC_APP_PRIVATE_KEY`, dispatching `sync.yml` once to confirm, then deleting the old key there.

## Branch protection (active ruleset)

`main` is protected by a GitHub ruleset named `main protection`. The ruleset is the active enforcement mechanism; the settings listed here are the canonical record because ruleset configuration lives in repo settings, not in git history.

Current rules:

| Rule | Configuration |
|------|---------------|
| Target | `~DEFAULT_BRANCH` (main) |
| Enforcement | Active |
| Bypass actors | None (applies to every contributor including the repo owner) |
| Pull request required | 0 approving reviews, squash-merge only, other merge methods blocked |
| Force pushes | Blocked (`non_fast_forward` rule) |
| Branch deletion | Blocked (`deletion` rule) |

Required status checks (a PR cannot merge until all 8 pass):

- `Validate registry.json`
- `Validate docs site`
- `Validate scaffold`
- `Registry sync check`
- `Public-repo safety scan`
- `feat/fix commits require VERSION bump`
- `CodeQL`
- `Run drift_check tests` (the full pytest suite)

Post-merge guard (not in required-contexts): `release.yml`'s `Check VERSION vs latest tag` job runs on every push to `main` and fails the release if `VERSION` is behind the latest tag. It is intentionally excluded from the PR-required list because it cannot run on a PR (`release.yml` only triggers on push), and including it would permanently block every PR.

DCO sign-off enforcement runs via the GitHub DCO App as a separate status check; it is not in the ruleset's required-checks list but PRs with unsigned commits are blocked by the App regardless.

Verify current state:

```bash
gh api repos/TMHSDigital/Developer-Tools-Directory/rulesets
gh api repos/TMHSDigital/Developer-Tools-Directory/rulesets/<id>
```

## Forbidden patterns

- `pull_request_target` combined with `actions/checkout` of PR code (RCE vector from forks).
- `${{ github.event.* }}` interpolated directly into a `run:` block (command injection).
- `eval` or `bash -c` with untrusted event data.
- Custom PATs for admin operations where the default `GITHUB_TOKEN` suffices.

## The About section

The GitHub About section (description, homepage, topics) is not updated by any workflow. The `GITHUB_TOKEN` does not have `administration:write`, and storing a PAT with that scope would create a supply-chain risk.

Instead, the maintainer runs:

```bash
python scripts/sync_from_registry.py --about
```

The command prints a `gh repo edit ...` invocation. The maintainer reviews and runs it locally.

## Updating a pinned SHA

When a third-party action releases a new version:

1. Find the commit SHA for the tag on GitHub (Actions tab or Releases page).
2. Update the `uses:` line with the new SHA and update the version comment.
3. Commit with `chore: bump <action> to <version>`.
4. Do not update multiple unrelated actions in the same commit.

## Known follow-ups

- `release-drafter/release-drafter` in `release-drafter.yml` is SHA-pinned (v7.11.0) and runs only on pushes to main. Dependabot proposes SHA bumps.
- Both conventions above are enforced by `tests/test_workflow_hygiene.py` (workflows) and `tests/test_composite_action_shape.py` (composite actions).
- `peter-evans/create-pull-request` in `sync.yml` and `catalog-refresh.yml` is SHA-pinned. Update as releases land.
- `actions/create-github-app-token` in `sync.yml` and `catalog-refresh.yml` is SHA-pinned (v3.4.0). Dependabot proposes SHA bumps. See "Bot pull requests (sync app)" above for the app and its secret.
