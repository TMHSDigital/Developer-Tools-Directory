# Contributing to Developer Tools Directory

Thank you for your interest in contributing. This guide covers everything you need to get started.

## Getting Started

1. Fork the repository
2. Clone your fork:
   ```bash
   git clone https://github.com/YOUR_USERNAME/Developer-Tools-Directory.git
   cd Developer-Tools-Directory
   ```
3. Install dependencies and run the tests:
   ```bash
   pip install -r requirements.txt -r requirements-test.txt
   python -m pytest
   ```
   CI runs the same suite on Python 3.11, 3.12 and 3.13.
4. Create a feature branch:
   ```bash
   git checkout -b feat/your-feature-name
   ```

## Repository Structure

```
Developer-Tools-Directory/
  registry.json              # Tool catalog (source of truth)
  standards/                 # Convention documentation (see standards/README.md)
  scaffold/
    create-tool.py           # Repo generator script
    templates/               # Jinja2 templates for new repos
  site-template/
    build_site.py            # Shared GitHub Pages build for tool repos
    template.html.j2         # HTML template with configurable branding
    fonts/                   # Self-hosted Inter + JetBrains Mono woff2 (+ OFL texts)
  docs/                      # GitHub Pages catalog site
  assets/                    # Logo image
  .github/workflows/         # CI/CD automation
```

## How to Add a New Tool to the Registry

For a repo that already exists, let the helper build the entry from the repo itself (type, skill/rule/MCP-tool counts, description, homepage, topics, language, license):

```bash
python scripts/register_tool.py --repo TMHSDigital/Your-Tool-Repo --category developer-tooling   # print the entry
python scripts/register_tool.py --repo TMHSDigital/Your-Tool-Repo --category developer-tooling --write
```

It shallow-clones the repo (or reads `--local PATH`) and reads GitHub metadata with `gh`. Without `--write` it only prints the entry, already checked by the validator. `--write` appends it, refuses a duplicate, and runs the sync (steps 1 and 2 below). Every field has an override flag (`--name`, `--description`, `--status`, `--topics`, `--license`, ...); run it with `--help`. New entries default to `experimental` status.

To write the entry by hand instead:

1. Open `registry.json` and add a new entry at the end of the array:

```json
{
  "name": "Your Tool Name",
  "repo": "TMHSDigital/Your-Tool-Repo",
  "slug": "your-tool-repo",
  "description": "One-line description of the tool",
  "type": "cursor-plugin",
  "category": "developer-tooling",
  "homepage": "https://tmhsdigital.github.io/Your-Tool-Repo/",
  "skills": 0,
  "rules": 0,
  "mcpTools": 0,
  "extras": {},
  "topics": ["topic-1", "topic-2"],
  "status": "active",
  "language": "Python",
  "license": "CC-BY-NC-ND-4.0",
  "pagesType": "static",
  "hasCI": true
}
```

2. Run the sync script - it regenerates every derived artifact (README tables and stats, CLAUDE.md, embedded registry in `docs/index.html`):

   ```bash
   python scripts/sync_from_registry.py
   ```

3. Verify the sync is clean:

   ```bash
   python scripts/sync_from_registry.py --check
   ```

4. Commit with `feat: add <tool-name> to registry`. Remember to sign off your commit (see DCO section below).

For a full end-to-end walkthrough including scaffolding the tool repo, see [`docs/contributors/adding-a-tool.md`](docs/contributors/adding-a-tool.md).

### Required fields

`scripts/validate_registry.py` is the authority (CI runs it as `Validate registry.json`); this table summarizes it.

The same rules are published as a JSON Schema, [`registry.schema.json`](registry.schema.json), also served at `https://tmhsdigital.github.io/Developer-Tools-Directory/registry.schema.json`. It is generated from the validator by `python scripts/sync_from_registry.py` (never edit it by hand; the sync check fails when it is stale). A top-level array cannot carry `$schema`, so map it in your editor to get completion and errors while you type. In VS Code or Cursor, add to `.vscode/settings.json`:

```json
{
  "json.schemas": [
    { "fileMatch": ["/registry.json"], "url": "./registry.schema.json" }
  ]
}
```

The schema cannot express the cross-entry checks (unique `slug` and `repo`); CI still runs the validator for those.

| Field | Type | Constraints |
|-------|------|-------------|
| `name` | string | Display name |
| `repo` | string | `Owner/RepoName` (exactly one `/`; unique, case-insensitive) |
| `slug` | string | Kebab-case, matches repo name, unique |
| `description` | string | One line, no em dashes |
| `type` | string | `cursor-plugin` or `mcp-server` |
| `homepage` | string | https URL; required unless `pagesType` is `none` |
| `skills` | int | >= 0 |
| `rules` | int | >= 0 |
| `mcpTools` | int | >= 0 |
| `extras` | object | Extra counts (snippets, templates, etc.); `{}` if none |
| `topics` | string[] | Discovery tags |
| `status` | string | `experimental`, `beta`, `active`, `maintenance`, `deprecated`, or `archived` (see [`standards/lifecycle.md`](standards/lifecycle.md)); new tools start at `experimental` |
| `language` | string | Primary language |
| `license` | string | `CC-BY-NC-ND-4.0`, `CC-BY-NC-ND-4.0 AND MIT`, `MIT`, or `Apache-2.0` |
| `pagesType` | string | `static`, `mkdocs`, or `none` |
| `hasCI` | bool | Whether repo has CI workflows |

Optional fields:

| Field | Type | Constraints |
|-------|------|-------------|
| `category` | string | Catalog stack link; one of the `CATEGORIES` keys in `scripts/validate_registry.py` (default `developer-tooling`) |
| `npm` | string | Package name in the `@tmhs/` scope. Required for `mcp-server` entries, except `experimental` ones and the `deployed-service` archetype |
| `archetype` | string | `deployed-service`: an mcp-server with no npm package; must omit `npm` |

There is intentionally no per-tool `version` field; do not add one.

## How to Write a New Standard

1. Create a new Markdown file in `standards/`:
   ```bash
   # Example: standards/testing.md
   ```

2. Structure the document:
   - Start with an H1 title
   - Include a brief overview paragraph
   - Use H2 sections for major topics
   - Include concrete examples and code blocks
   - Write for public readership - no internal references

3. Add the standard to two index locations, then regenerate the catalog (the site's standards grid is generated, and the `Registry sync check` fails otherwise):
   - `standards/README.md` - add a row to the table
   - `README.md` - add a row to the Standards table
   - run `python scripts/sync_from_registry.py`

4. If the standard affects scaffold output, update the corresponding `.j2` template in `scaffold/templates/`.

5. Commit with `feat: add <standard-name> standard`

### Drift checker

Tool repos carry a `standards-version` signal in their agent files
(`AGENTS.md`, `CLAUDE.md`, `skills/*/SKILL.md`, `rules/*.mdc`). The
drift checker (`scripts/drift_check/`) verifies these against the
meta-repo `STANDARDS_VERSION` (not `VERSION`) and surfaces other
ecosystem-policy mismatches (broken standards links, required references,
required workflows, stale aggregate counts).

Bump `STANDARDS_VERSION` only when what tool repos must contain changes:
MINOR when tool repos need to re-align (new required elements, changed
frontmatter, new findings), PATCH for clarifications. Scaffold, registry
and docs changes that do not change the standards surface leave it alone.
See [`standards/versioning.md`](standards/versioning.md).

The checker runs automatically: on push to `main` (when checker code
or standards change), weekly on schedule, and on demand via
`workflow_dispatch`. See [`docs/drift-check-token-setup.md`](docs/drift-check-token-setup.md)
for how the cross-repo sparse-checkout authenticates (the built-in
`GITHUB_TOKEN`; no secret to configure).

For local runs, from the root of this repo:

```bash
python -m scripts.drift_check.cli --local /path/to/tool-repo
```

To see which repos still carry an older copy of a scaffold workflow (for example while rolling a template fix out to the fleet), add the opt-in workflow-content check. It compares each workflow with what the scaffold renders today, ignoring comments and version pins, and reports `info` findings only, so it never fails CI:

```bash
python -m scripts.drift_check.cli --local /path/to/tool-repo --workflow-content --verbose
```

It needs Jinja2 (`pip install -r requirements.txt`) to render the scaffold.

To roll the scaffold's workflows out to a local clone, add `--fix-workflows`. It writes the scaffold render of each missing required workflow, and rewrites each workflow the workflow-content check reports as different, carrying over the repo's own `uses: actions/*@vN` pins, meta composite action `@vX.Y` pins and `meta-repo-ref` / `ref` values. It prints one line per file (to stderr) and never commits: review the diff, restore any deliberate local edit (a rewrite drops the repo's own comments and changes), and commit yourself. It works on `--local` clones only and refuses `--remote` and `--all`; the composite action never passes it.

```bash
python -m scripts.drift_check.cli --local /path/to/tool-repo --fix-workflows --workflow-content --verbose
```

A repo with `workflow-content` in its `skip_checks` is left untouched, and one with `required-workflows` there gets no missing workflows written. To keep one workflow out of both the check and the rewrite, add a full-line `# drift-ignore: workflow-content` comment to it (an optional `reason="..."` is shown in the report).

To find scaffold TODO placeholders a repo still ships (`description: TODO - describe this skill` and the like), add the opt-in placeholders check. It matches only the exact text the scaffold writes, so your own TODO notes are not flagged. A placeholder `description` is a warning, because agents read it to decide when to load a skill or rule; placeholder body text is `info`:

```bash
python -m scripts.drift_check.cli --local /path/to/tool-repo --placeholders --verbose
```

It is off by default because a freshly scaffolded repo carries these placeholders until you fill them in.

## How to Update the Scaffold

### Editing an existing template

1. Edit the `.j2` file in `scaffold/templates/`
2. Test locally:
   ```bash
   python scaffold/create-tool.py --name "Test Plugin" --description "Test description" --mcp-server --skills 2 --rules 1 --no-register --output ../scaffold-test
   ```
   This one-line form works in bash, PowerShell and cmd, and writes to a scratch directory next to your checkout so nothing lands in the repo. `--no-register` keeps the test repo out of `registry.json`.
3. Verify the generated files look correct
4. Commit with `fix:` or `chore:` prefix

### Adding a new template

1. Create the `.j2` file in `scaffold/templates/`
2. Render it from `_render_repo()` in `scaffold/generator.py` via `write_file()`
3. Run a test generation and verify the new file appears
4. Update `README.md` "What it generates" section if visible to users
5. Commit with `feat: add <template-name> scaffold template`

### Template syntax

Templates use Jinja2. Available context variables:

| Variable | Type | Description |
|----------|------|-------------|
| `name` | string | Display name |
| `slug` | string | Kebab-case identifier |
| `description` | string | One-line description |
| `type` | string | `cursor-plugin` or `mcp-server` |
| `has_mcp` | bool | Whether MCP server scaffold is included |
| `skills` | list | Skill name strings |
| `rules` | list | Rule name strings |
| `skill_count` | int | Number of skills |
| `rule_count` | int | Number of rules |
| `license_spdx` | string | SPDX license identifier |
| `license_key` | string | License key for template selection |
| `author_name` | string | Author name |
| `author_email` | string | Author email |
| `repo_owner` | string | GitHub org (TMHSDigital) |
| `repo_name` | string | Repository name (same as slug) |
| `standards_version` | string | Current `STANDARDS_VERSION`, stamped into generated signals |
| `meta_major`, `meta_minor`, `meta_patch`, `meta_version` | int / string | Meta-repo `VERSION` parts, used to derive action pins |
| `year` | int | Current year (license headers) |
| `deployed_service` | bool | mcp-server deployed-service archetype |

## How to Update the Catalog Site

The catalog site lives in `docs/` and is vanilla HTML/CSS/JS with zero dependencies.

- `docs/index.html` - the whole site: markup, inline CSS, and inline JS (sorting, search and capability view, stack links, URL state)
- Generated regions (tools table rows, stack links, intro counts, standards list, design tokens, embedded registry and search JSON) come from `scripts/sync_from_registry.py`; do not edit them by hand

The `pages.yml` workflow copies `registry.json` and `assets/` into `docs/` at deploy time, so you don't need to manually copy files.

To test locally, open `docs/index.html` in a browser. The page embeds all its data, so it works the same from disk as on GitHub Pages.

## How to Update the Site Template

The unified site template (`site-template/`) powers GitHub Pages for all tool repos. Tool repos pin the template to a meta-repo `v<MAJOR>.<MINOR>` tag, so a merged change reaches their sites only after a meta-repo release moves that tag and the repo deploys again (repos still on an unpinned `main` checkout pick it up at their next deploy).

### Files

| File | Purpose |
|------|---------|
| `site-template/template.html.j2` | Jinja2 HTML template rendered by each tool repo |
| `site-template/build_site.py` | Build script that reads repo data and renders the template |
| `site-template/fonts/` | Self-hosted Inter and JetBrains Mono woff2 files and their OFL license texts (keep them together) |
| `site-template/SETUP-PROMPT.md` | Full schema reference for `site.json`, `mcp-tools.json`, data flow |

### Testing locally

```bash
python site-template/build_site.py --repo-root ../tool-repo --out ../tool-test
```

Open the generated `index.html` in a browser to verify. Repeat for at least one other tool repo to confirm the template works across different data shapes.

### Rebuilding all tool repos after a template change

After modifying `template.html.j2` or `build_site.py`, rebuild every tool repo that uses the site template (every registry entry with `pagesType: static` except the ones that build their own site) locally to check them. This loop needs a POSIX shell (bash, or Git Bash on Windows); it does not run in PowerShell or cmd:

```bash
python - <<'PY' | while read -r repo; do
import json
for t in json.load(open("registry.json")):
    if t.get("pagesType") == "static":
        print(t["repo"].split("/")[1])
PY
  [ -d "$TOOLS_ROOT/$repo" ] && python site-template/build_site.py --repo-root "$TOOLS_ROOT/$repo" --out "../site-check/$repo"
done
```

Where `$TOOLS_ROOT` is the parent directory containing your checkouts of each tool repo, and `../site-check/` is a scratch output directory next to your checkout. Do not commit the rebuilt `docs/index.html` to the tool repos: their `pages.yml` builds the site in CI at deploy time. Repos pinned to a meta-repo tag pick up the change after a release moves that tag; older repos that check the template out from `main` pick it up on their next deploy.

### Adding a new site.json field

1. Add the field to `build_site.py` - load it from `site.json` and pass it in the template context
2. Use the field in `template.html.j2` with a Jinja2 conditional so existing repos without the field still render correctly
3. Document the field in `site-template/SETUP-PROMPT.md` (schema table, example, and customization guide)
4. Add a default value to the scaffold's `site.json.j2` template if applicable
5. Test with a repo that uses the field and one that doesn't
6. Commit with `feat: add <field-name> support to site template`

## Pull Request Process

### Branch protection

`main` is protected by an active ruleset (`main protection`). All contributions, including from the repo owner, must land through a pull request. Direct pushes, force pushes, and branch deletion are blocked. The bypass-actors list is empty.

- Required approvals: 0 (solo-maintainer repo).
- Merge method: squash merge only; merge commits and rebase merges are blocked.
- All 8 required status checks listed under [CI checks](#ci-checks) must pass before merge is allowed.

### Branch naming

Use descriptive branch names with a type prefix:
- `feat/add-tool-name` - new registry entries or standards
- `fix/correct-registry-field` - corrections
- `chore/update-jinja2` - dependency or CI changes
- `docs/improve-scaffold-docs` - documentation improvements

### Commit style

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add kubernetes developer tools to registry
fix: correct homepage URL for steam-mcp
docs: clarify scaffold --license flag usage
chore: bump Jinja2 to 3.1.5
```

### Versioning

The meta-repo uses a `VERSION` file at the repo root as the single source of truth for its own version. When your PR lands a user-visible feature or bug fix, bump `VERSION` in the same PR.

Rules:

- `VERSION` contains a single semver line, no `v` prefix, LF line ending (`1.6.1`).
- Any commit whose subject starts with `feat:` or `fix:` (including scoped variants like `feat(registry):`) requires a `VERSION` bump in the same PR. The `version-bump-check` CI job enforces this, and it is a required status check in the branch-protection ruleset, so a PR without the bump cannot be merged.
- `chore:`, `docs:`, `ci:`, `refactor:`, `test:`, and `style:` commits do not require a bump.
- Bump kind is at your discretion and guided by semver: breaking behavior change to a published contract is major, new capability is minor, correction with no behavior change is patch.
- Escape hatch: add `[skip version]` to the commit subject or body for workflow-only changes that slipped into a `feat:`/`fix:` subject. Use sparingly.

On merge to `main`, `release.yml` compares `VERSION` against the latest tag. If `VERSION` is ahead, it creates tag `v<VERSION>` and a GitHub Release. If they match, the workflow no-ops. If `VERSION` is lower, the workflow fails and refuses to downgrade.

Tool repos use the same bump-in-the-PR idea with the version in their manifest (`plugin.json` or `package.json`) instead of a `VERSION` file; see [`standards/versioning.md`](standards/versioning.md).

### Review checklist

Before submitting a PR, verify:

- [ ] `registry.json` is valid JSON (run `python -c "import json; json.load(open('registry.json'))"`)
- [ ] No em dashes or en dashes in any content (see [`standards/writing-style.md`](standards/writing-style.md))
- [ ] No hardcoded credentials, tokens, business emails, or local filesystem paths
- [ ] If registry changed: run `python scripts/sync_from_registry.py` and commit the result
- [ ] `python scripts/sync_from_registry.py --check` exits 0
- [ ] If standard added: both `standards/README.md` and `README.md` tables are updated
- [ ] If scaffold changed: dry-run test passes
- [ ] If any commit is `feat:` or `fix:`: `VERSION` is bumped in the same PR (see Versioning section)
- [ ] Commit messages follow conventional format and are `Signed-off-by:` (see DCO section)

### CI checks

All PRs must pass these 8 required status checks (enforced by the `main protection` ruleset, not just advisory):

- `Validate registry.json` - JSON schema and required fields
- `Validate docs site` - `scripts/check_docs_site.py`: the catalog page parses, has its required elements and valid embedded JSON, renders one row and detail row per shown tool, loads nothing from another origin, and its inline scripts pass `node --check`
- `Validate scaffold` - Python syntax and scaffold dry-run
- `Registry sync check` - `scripts/sync_from_registry.py --check` exits 0
- `Public-repo safety scan` - no leaked emails, drive paths, unsafe DOM sinks, or committed secrets
- `feat/fix commits require VERSION bump` - enforces the rule in the Versioning section, checking the PR title (the squash commit subject) as well as each commit
- `CodeQL` - security scan on Python code
- `Run drift_check tests` - `ruff check` and the full pytest suite under `tests/` on Python 3.11 to 3.13

`validate.yml` also runs `Catalog browser smoke` (not required): `tests/browser/catalog_smoke.cjs` drives `docs/index.html` in headless Chromium. To run it locally: `npm install --prefix <dir> playwright@<version in validate.yml>`, `npx --prefix <dir> playwright install chromium`, then `NODE_PATH=<dir>/node_modules node tests/browser/catalog_smoke.cjs`.

`release.yml`'s `Check VERSION vs latest tag` runs on every push to `main` and will fail the release if `VERSION` is behind the latest tag. It is a post-merge guard, not a PR gate, so it is not in the required-contexts list.

Additional (non-required) checks run on most PRs: dependency review, Socket Security. These provide signal but do not gate merges.

## Style Guidelines

- **No em dashes.** Use regular hyphens (-) or rewrite the sentence.
- **No hardcoded credentials.** Environment variables or config files only.
- **Concise descriptions.** No filler text or marketing language.
- **Public readership.** All content should make sense to external contributors.
- **Consistent formatting.** Use existing files as reference for Markdown structure.

## Developer Certificate of Origin (DCO)

All contributions must be signed off under the [Developer Certificate of Origin 1.1](https://developercertificate.org/). This is a lightweight way to certify that you wrote the contribution or have the right to submit it.

### How to sign off

Add `Signed-off-by: Your Name <your-email>` to the end of every commit message. Git can do this automatically with the `-s` flag:

```bash
git commit -s -m "feat: add new standard"
```

Your name and email must match your Git identity. Use a real name - pseudonyms are not accepted.

The name and email in the sign-off become part of the public Git history and cannot be removed after the pull request merges. The no-reply address GitHub gives your account (shown under Settings, Emails) satisfies the DCO if you do not want to publish a personal address.

If you forget to sign off, amend the commit:

```bash
git commit --amend -s --no-edit
git push --force-with-lease
```

### Inbound license grant

By submitting a contribution to this repository, you certify that you have the right to do so under the Developer Certificate of Origin 1.1, and you grant TMHSDigital a perpetual, worldwide, non-exclusive, royalty-free, irrevocable license to use, reproduce, prepare derivative works of, publicly display, publicly perform, sublicense, and distribute your contribution under the project's current license (CC-BY-NC-ND-4.0) or any successor license chosen by the project.

This grant exists because CC-BY-NC-ND-4.0's "NoDerivatives" clause would otherwise prevent the project from accepting pull requests (every PR is a derivative). See [`standards/licensing.md`](standards/licensing.md) for the full rationale.

### Enforcement

Sign-off is not enforced by a status check: no DCO App is installed on this repository and the `main` ruleset requires no sign-off check. The maintainer checks every commit's `Signed-off-by:` trailer at review and asks for a fixed sign-off (`git commit --amend -s` or `git rebase --signoff`) before merging. If an automated check is added later, contributors do not need to do anything different - just sign off.

## Code of Conduct

This project follows the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md). By participating, you agree to uphold this code.
