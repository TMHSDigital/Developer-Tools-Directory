# Plugin Manifest

The `.cursor-plugin/plugin.json` file is the plugin manifest. It declares the plugin's identity, contents, and metadata.

## Required Fields

| Field | Type | Description |
| --- | --- | --- |
| `name` | `string` | Kebab-case identifier (e.g., `cfx-developer-tools`). Must match `^[a-z0-9]+(-[a-z0-9]+)*$`. |
| `displayName` | `string` | Human-readable name shown in the marketplace |
| `description` | `string` | One-line summary of what the plugin does |
| `version` | `string` | Semver version (e.g., `1.0.0`). **Managed by CI -- do not edit manually.** |
| `author` | `object` | `{ "name": "TMHSDigital", "email": "..." }` |
| `license` | `string` | SPDX identifier (e.g., `CC-BY-NC-ND-4.0`) |
| `keywords` | `string[]` | Discovery tags for the marketplace |
| `skills` | `string[]` | Relative paths to SKILL.md files |
| `rules` | `string[]` | Relative paths to .mdc rule files |

## Example

```json
{
  "name": "example-developer-tools",
  "displayName": "Example Developer Tools",
  "description": "Cursor IDE plugin for Example development",
  "version": "1.0.0",
  "author": {
    "name": "TMHSDigital",
    "email": "contact@users.noreply.github.com"
  },
  "license": "CC-BY-NC-ND-4.0",
  "keywords": ["example", "cursor-plugin", "mcp"],
  "skills": [
    "skills/getting-started/SKILL.md",
    "skills/advanced-usage/SKILL.md"
  ],
  "rules": [
    "rules/code-conventions.mdc",
    "rules/security.mdc"
  ]
}
```

## Validation

The `validate.yml` workflow checks:

1. JSON is syntactically valid
2. All required fields are present
3. `name` is lowercase kebab-case
4. Every path in `skills` points to an existing file
5. Every path in `rules` points to an existing file

## Version Management

The `version` field is the **single source of truth** for the project version. Bump it in the pull request that should release (`feat:` minor, `feat!:` or `BREAKING CHANGE` major, anything else patch), and update the README badge, `CHANGELOG.md`, the `CLAUDE.md` `**Version:**` line and the `ROADMAP.md` `**Current:**` line in the same PR. The `validate-version` job fails the PR if they disagree.

On merge, `release.yml` reads this field, creates tag `vX.Y.Z` if it does not exist yet, and creates the GitHub Release. It never writes to `main`. A hand-made tag does not change this field, so do not create release tags manually. See [versioning.md](versioning.md).
