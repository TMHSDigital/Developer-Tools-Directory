# Commit Conventions

All TMHSDigital developer tool repos use [Conventional Commits](https://www.conventionalcommits.org/). Commit types guide the version bump the author makes in the PR; the release workflow only tags the version the PR set and never computes a bump from commits (see [versioning.md](versioning.md)).

## Format

```
<type>(<scope>): <description>

[optional body]

[optional footer]
```

- **type** is required
- **scope** is optional (e.g., `feat(mcp):`, `fix(skills):`)
- **description** is a concise summary of the change -- describe the "why", not the "what"

## Types and Version Bumps

The Bump column is the bump the author makes in the PR when the PR should ship a release. "None required" means the PR can merge without changing the version; if you do want to release it, bump patch.

| Type | Bump | When to use |
| --- | --- | --- |
| `feat:` | **minor** | A new feature, skill, rule, MCP tool, or capability |
| `feat!:` | **major** | A breaking change (also signaled by `BREAKING CHANGE` in footer) |
| `fix:` | patch | A bug fix |
| `perf:` | none required | Performance improvements |
| `chore:` | none required | Maintenance, dependency updates |
| `docs:` | none required | Documentation-only changes |
| `refactor:` | none required | Code restructuring without behavior change |
| `test:` | none required | Adding or updating tests |
| `style:` | none required | Formatting, whitespace, linting fixes |
| `ci:` | none required | CI/CD workflow changes |

## Examples

```
feat: add state-bags skill for entity data sync

fix(mcp): handle missing category field in native lookup

chore: bump mkdocs-material to 9.5

docs: add troubleshooting section to getting-started guide

feat!: rename scaffold_resource_tool to scaffold_tool

feat(skills): add NUI Svelte template

BREAKING CHANGE: remove deprecated lua54 directive support
```

## Rules

1. **One logical change per commit.** Don't bundle unrelated changes.
2. **Use imperative mood** in the description: "add feature" not "added feature" or "adding feature".
3. **Keep the first line under 72 characters.**
4. **Releases come from version bumps, not from commit types.** Use the commit types in a PR to choose the bump, then change the version in that PR (see [versioning.md](versioning.md)). A merge that does not change the version, such as a docs-only or CI-only change, never cuts a release.

## Breaking Changes

A breaking change calls for a **major** version bump in the PR. Signal it with either:

- An exclamation mark after the type: `feat!: remove legacy API`
- A `BREAKING CHANGE` footer in the commit body

Use breaking changes sparingly. Most plugin changes are additive (new skills, rules, tools) and should be `feat:` (minor).
