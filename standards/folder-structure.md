# Folder Structure

Canonical repository layout for TMHSDigital developer tool repos. Items marked **(optional)** may be omitted if the repo does not need them.

```
<tool-name>/
  .cursor-plugin/
    plugin.json               # Plugin manifest -- version source of truth
  .cursor/                    # (optional) Cursor IDE config
    mcp.json                  # MCP server connection config
  .cursorrules                # Root cursor rules file
  .github/
    workflows/
      validate.yml            # PR/push validation checks (incl. validate-version)
      release.yml             # Tags + GitHub Release for the version bumped in the PR
      drift-check.yml         # Required: ecosystem drift check
      stale.yml               # Stale issue/PR cleanup
      label-sync.yml          # Path-based PR labels
      pages.yml               # GitHub Pages deployment
    scripts/                  # (optional) CI helper scripts
  assets/
    logo.png                  # 512x512 plugin logo
    logo-docs.png             # (optional) Logo variant for docs site
    favicon.png               # (optional) 32x32 favicon
  docs/
    index.html                # GitHub Pages landing page
    assets/                   # (optional) Docs-specific static assets
  mcp-server/                 # (optional) Python MCP server
    server.py                 # Entry point
    tools/                    # Tool module files
    data/                     # JSON data files
    requirements.txt          # Pinned Python dependencies
  rules/                      # Cursor rule files (.mdc)
  skills/                     # AI skill directories
    <skill-name>/
      SKILL.md                # Skill definition with YAML frontmatter
  snippets/                   # (optional) Code snippet files
  templates/                  # (optional) Starter project templates
  tests/                      # (optional) Test suite
  AGENTS.md                   # AI agent guidance
  CHANGELOG.md                # Manually maintained release history
  CLAUDE.md                   # (optional) Claude Code agent guidance
  CODE_OF_CONDUCT.md          # (optional) Community code of conduct
  CONTRIBUTING.md             # Contribution guidelines
  LICENSE                     # CC-BY-NC-ND-4.0 by default
  README.md                   # Project README
  ROADMAP.md                  # (optional) Release roadmap
  SECURITY.md                 # (optional) Security policy
```

## Key Conventions

### `.cursor-plugin/plugin.json`

This is the **only** source of truth for the current version. Bump it in the pull request that should release; `release.yml` reads it and tags that version, and never writes to `main`. See [versioning.md](versioning.md).

### `skills/<name>/SKILL.md`

Each skill lives in its own directory. The `SKILL.md` file starts with YAML frontmatter; [skills.md](skills.md) defines the required fields (`name`, `description`, `standards-version`) and the optional ones.

### `rules/<name>.mdc`

Rule files use `.mdc` extension and must start with YAML frontmatter containing `description`, `globs`, and `alwaysApply`.

### `docs/`

For GitHub Pages deployment. Can be a static HTML site (recommended) or the source for an MkDocs Material build. See [GitHub Pages](github-pages.md).

### `mcp-server/`

Only present in repos that bundle a Python MCP server. The server is configured in `.cursor/mcp.json` and starts automatically when Cursor invokes a tool.

### `tests/`

When present, tests are run by the `validate.yml` workflow. Use `pytest` for Python MCP servers.

## mcp-server repos

Repos of type `mcp-server` use a different layout (TypeScript `src/`, `package.json` as the version source, `ci.yml`, `publish.yml`); see [mcp-server.md](mcp-server.md) and the scaffold output of `scaffold/create-tool.py --type mcp-server`.

## Files That CI Manages

Do **not** create these by hand -- `release.yml` creates them from the version in `plugin.json`:

- Git tags (`vX.Y.Z`, plus the floating `vMAJOR` and `vMAJOR.MINOR`)
- GitHub Releases

The `version` field in `plugin.json`, the README version badge, and the version lines in `CHANGELOG.md`, `CLAUDE.md` and `ROADMAP.md` are edited by you in the release PR and checked by `validate-version`. The GitHub repo About section is not changed by any workflow; see `scripts/check_fleet_about.py` in the meta-repo for the drift report.

## Files You Maintain Manually

- `CHANGELOG.md` -- update when making significant changes
- All skill, rule, snippet, and template content
- `AGENTS.md` and `CLAUDE.md`
- `README.md` (bump the version badge together with `plugin.json`)
