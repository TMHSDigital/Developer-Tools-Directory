# Versioning

All TMHSDigital developer tool repos use [Semantic Versioning](https://semver.org/). The version is bumped by a person in a pull request; CI only tags and releases it. `main` is protected for everyone (see [ci-cd.md](ci-cd.md)), so no workflow ever commits to it.

## Source of Truth

The source of truth for the current version is the `version` field in `.cursor-plugin/plugin.json` (cursor-plugin repos) or `package.json` (mcp-server repos).

Other files quote it and must agree with it: the README version badge, the newest `CHANGELOG.md` section, the `**Version:**` line in `CLAUDE.md`, and the `**Current:**` line in `ROADMAP.md`. In cursor-plugin repos the scaffolded `validate.yml` has a `validate-version` job that fails the PR when any of them disagree.

## How Versions Change

```
PR that should release
  -> author picks the bump from the conventional commits in the PR
  -> bumps version in plugin.json / package.json
  -> updates README badge, CHANGELOG section, CLAUDE.md, ROADMAP.md
  -> validate.yml checks they agree
merge to main
  -> release.yml reads the version
  -> if tag vX.Y.Z does not exist: pushes it (plus floating vMAJOR and vMAJOR.MINOR)
     and creates the GitHub Release
  -> otherwise: nothing to release
```

A PR that does not bump the version merges without a release, so docs-only and chore-only changes never cut one. A `feat:` or `fix:` that lands under an already-released version (for example, two PRs made the same bump) fails `release.yml` with the list of unreleased commits; bump the version in a follow-up PR. Add `[skip version]` to a commit's subject or body to opt a workflow-only change out. For mcp-server repos, `npm version <patch|minor|major> --no-git-tag-version` bumps `package.json` and keeps the lockfile in sync; library servers then publish from the release (see [mcp-server.md](mcp-server.md)).

## Bump Rules

Pick the bump from the commits in the PR:

| Commit pattern | Bump | Example |
| --- | --- | --- |
| `feat!:`, `fix!:` or a `BREAKING CHANGE` footer | **major** (X.0.0) | `feat!: remove deprecated API` |
| `feat:` or `feat(scope):` | **minor** (x.Y.0) | `feat: add new skill` |
| Anything else | **patch** (x.y.Z) | `fix: handle null in lookup` |

### Patch releases and themed roadmap rows

Patch releases (`x.y.Z`) do NOT get a row in `ROADMAP.md`'s themed-release table. The roadmap table tracks human-curated milestones with a theme line per row (e.g., `v0.12.0 - Niche, Scout, and Extras`); inventing a theme for a patch would dilute the table's signal. Patch releases appear in `CHANGELOG.md` and in the `**Current:** vX.Y.Z` line at the top of `ROADMAP.md`, both updated in the release PR.

Minor and major releases SHOULD get a roadmap row, with the theme set during the planning of that release.

## What NOT to Do

- **Do not create release tags by hand.** `release.yml` creates `vX.Y.Z` from the version in the manifest. A hand-made tag does not change the manifest, so the next release would still be cut from the old version.
- **Do not let a workflow commit to `main`.** Branch protection blocks it; bump in the PR instead.
- **Do not bump the version in only one file.** Update every file listed under "Source of Truth" in the same PR.

## Pre-1.0 Development

During initial development (`0.x.y`), the same rules apply but with the understanding that the API is unstable. The first release is cut at the scaffolded version (`0.1.0`): date its `CHANGELOG.md` heading in the PR that should release it. Bump to `1.0.0` in a PR once the plugin is feature-complete and validated.

## Release Notes

GitHub Releases are created with `--generate-notes`, which groups merged PRs. `CHANGELOG.md` is the curated, human-readable history and is written in the release PR.

## Repos created before this model

Tool repos scaffolded before this model may still carry a `release.yml` that computes the bump from commits and pushes a bump commit to `main`, often with the [`release-doc-sync`](release-doc-sync.md) action. That only works while `main` has no protection, which [ci-cd.md](ci-cd.md) requires. Move such a repo to this model before turning on branch protection.

## Two version files in the meta-repo

The meta-repo root contains two separate version files that serve distinct purposes and move independently.

### `VERSION` - meta-repo release version

Tracks the release history of the meta-repo itself (registry additions, scaffold changes, doc updates, new CI workflows). Bumped by hand in the PR (the `VERSION` file), using the same conventional-commit rules as tool repos; the `version-bump-check` job requires a bump for `feat:` and `fix:` PRs, and `release.yml` tags the new version after merge. Registry additions (`feat:`) force a MINOR bump here. This number appears in GitHub Releases and the release changelog but has no direct meaning to tool repos.

### `STANDARDS_VERSION` - ecosystem standards surface version

Tracks the version of the standards that tool repos are expected to comply with. Tool repos embed this value as a `<!-- standards-version: X.Y.Z -->` marker in AGENTS.md and CLAUDE.md, and as a `standards-version:` frontmatter key in each `SKILL.md` and `.mdc` rule; those are the files the drift checker reads. The drift checker compares each tool repo's embedded marker against this file, not against `VERSION`.

`STANDARDS_VERSION` moves **only** when the standards surface actually changes in a way that requires tool repos to update:

- **MAJOR** (e.g., `1.x.y` to `2.0.0`) - an incompatible change to the standards themselves. New required elements, removed fields, or restructured file conventions that existing tool repos will fail to validate against without re-alignment.
- **MINOR** (e.g., `1.6.x` to `1.7.0`) - standards changed in a way that tool repos need to re-align with. Typical triggers: new required elements in agent files, changed frontmatter schemas, new required standards references, restructured validation rules, or new checks in the drift checker that introduce findings for existing tool-repo content. A fleet-wide re-stamp session is typically scheduled after a MINOR bump.
- **PATCH** (e.g., `1.7.0` to `1.7.1`) - clarifications or additions that do not change the standards surface. Tool repos with a PATCH-behind marker are reported as `info` by the drift checker - visible in verbose runs but not blocking CI.

Registry-only changes, scaffold improvements, docs additions, and other meta-repo work that does not change what tool repos are required to contain **do not** bump `STANDARDS_VERSION`, even if they bump `VERSION`.

The drift checker enforces this mapping via the `same-major-minor` signal policy (see `standards/drift-checker.config.json`). Tool repos whose `standards-version` marker differs from `STANDARDS_VERSION` in MAJOR or MINOR are reported as `error`; PATCH differences are `info`; tool values ahead of meta are `warn`. In a tool repo's own drift check (`mode: self`) only `error` findings fail the job; warnings, including the deliberately over-eager `stale-counts` check, are listed for review. The meta-repo's fleet run (`mode: all`) also fails on warnings. Set the action's `fail-on` input to change either default.
