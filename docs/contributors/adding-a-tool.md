# Adding a Tool: Worked Example

A complete end-to-end walkthrough of adding a new tool to the Developer Tools Directory, from scaffold to PR to merge. Every command is copy-pasteable. This example adds a fictional tool called "Cloudflare Developer Tools".

## Prerequisites

- A GitHub account in the TMHSDigital organization (or a fork with intent to PR back)
- Python 3.11 or later (CI tests 3.11 to 3.13) and `pip install -r requirements.txt`
- `git` with DCO sign-off configured (see [`CONTRIBUTING.md`](../../CONTRIBUTING.md))
- `gh` CLI authenticated

## Step 1: Scaffold the tool repo

From your local checkout of Developer-Tools-Directory:

```bash
python scaffold/create-tool.py \
  --name "Cloudflare Developer Tools" \
  --description "Cursor IDE plugin for Cloudflare Workers, Pages, and edge platform workflows" \
  --mcp-server \
  --skills 6 \
  --rules 4 \
  --license cc-by-nc-nd-4.0 \
  --output ../
```

This produces `../cloudflare-developer-tools/` with the full standards-compliant layout (here a cursor-plugin with a Python MCP server), and, because registration is on by default, validates a new `experimental` entry, adds it to `registry.json`, and regenerates the README, CLAUDE.md, and docs site. Pass `--no-register` only for a throwaway trial run.

## Step 2: Push the new repo

```bash
cd ../cloudflare-developer-tools
git init -b main
git add .
git commit -s -m "feat: initial scaffold"
gh repo create TMHSDigital/cloudflare-developer-tools \
  --public \
  --description "Cursor IDE plugin for Cloudflare Workers, Pages, and edge platform workflows" \
  --homepage "https://tmhsdigital.github.io/cloudflare-developer-tools/"
git remote add origin https://github.com/TMHSDigital/cloudflare-developer-tools.git
git push -u origin main
```

At this point the tool repo exists with placeholder skills and rules. Its first push also runs `release.yml`, which tags `v0.1.0` (the scaffolded version) and creates the first GitHub Release; the Pages workflow deploys `https://tmhsdigital.github.io/cloudflare-developer-tools/`.

Now protect `main` with the ruleset from [`standards/ci-cd.md`](../../standards/ci-cd.md) (pull request required, no force pushes, empty bypass list). The scaffolded release workflow never pushes to `main`, so it keeps working. From here on, every change lands through a pull request.

## Step 3: Populate skills, rules, and MCP tools

Follow [`standards/skills.md`](../../standards/skills.md), [`standards/rules.md`](../../standards/rules.md), and [`standards/mcp-server.md`](../../standards/mcp-server.md). Verify with:

```bash
python -c "
import pathlib
for p in pathlib.Path('skills').glob('*/SKILL.md'):
    text = p.read_text(encoding='utf-8')
    front, body = text.split('---', 2)[1:]
    keys = {line.split(':', 1)[0].strip() for line in front.splitlines() if ':' in line and not line.startswith(' ')}
    assert {'name', 'description', 'standards-version'} <= keys, p
    assert '## Trigger' in body, p
print('skills ok')
"
```

The required fields and the `## Trigger` section are defined in [`standards/skills.md`](../../standards/skills.md). The generated `validate.yml` also checks frontmatter, counts, and version consistency on every PR.

Add tests under `tests/` per [`standards/testing.md`](../../standards/testing.md). CI blocks the merge if tests fail.

## Step 4: Cut a release

The version is bumped in a pull request; CI only tags it (see [`standards/versioning.md`](../../standards/versioning.md)). With real skills and tools in place, release `0.2.0`:

```bash
git checkout -b feat/first-content-release
# 1. .cursor-plugin/plugin.json: "version": "0.2.0"
# 2. README.md badge: version-0.2.0-blue
# 3. CHANGELOG.md: add "## [0.2.0] - YYYY-MM-DD" above the 0.1.0 section
#    (and replace "Unreleased" on the 0.1.0 heading with its release date)
# 4. CLAUDE.md "**Version:** 0.2.0" and ROADMAP.md "**Current:** v0.2.0"
git commit -s -am "feat: first content release"
git push -u origin feat/first-content-release
gh pr create --fill
```

The `validate-version` check fails the PR if any of those files disagree. On merge, `release.yml` tags `v0.2.0` and creates the GitHub Release. Keep the version below `1.0.0` until the tool meets the `active` criteria in [`standards/lifecycle.md`](../../standards/lifecycle.md).

## Step 5: Register the tool in the directory

Back in your Developer-Tools-Directory checkout:

```bash
git checkout -b feat/register-cloudflare
```

The scaffold already appended an entry for the tool to `registry.json` in Step 1. Update it now that the tool has real content: counts, topics, status, and category. To see the values measured from the repo, run `python scripts/register_tool.py --repo TMHSDigital/cloudflare-developer-tools --category infrastructure`: it prints a complete entry (counts, topics, homepage, license) without changing anything. For a repo that was not scaffolded here, add `--write` to append the entry and run the sync in one step. It should look like this (there is intentionally no `version` field; the catalog tracks tools by repo and homepage):

```json
{
  "name": "Cloudflare Developer Tools",
  "repo": "TMHSDigital/cloudflare-developer-tools",
  "slug": "cloudflare-developer-tools",
  "description": "Cursor IDE plugin for Cloudflare Workers, Pages, and edge platform workflows",
  "type": "cursor-plugin",
  "category": "infrastructure",
  "homepage": "https://tmhsdigital.github.io/cloudflare-developer-tools/",
  "skills": 6,
  "rules": 4,
  "mcpTools": 20,
  "extras": {},
  "topics": ["cloudflare", "workers", "pages", "edge", "serverless"],
  "status": "beta",
  "language": "Python",
  "license": "CC-BY-NC-ND-4.0",
  "pagesType": "static",
  "hasCI": true
}
```

`category` picks the catalog stack link; allowed values are listed in `CATEGORIES` in [`scripts/validate_registry.py`](../../scripts/validate_registry.py), which also enforces the rest of the schema (`python scripts/validate_registry.py`).

The scaffold registered the tool as `experimental`. Move it to `beta` here because it now has a release tag and a deployed docs site; `active` needs `1.0.0` and the graduation checklist in [`standards/lifecycle.md`](../../standards/lifecycle.md). `"language": "Python"` because this example uses the Python MCP server from `--mcp-server`.

## Step 6: Regenerate derived artifacts

```bash
python scripts/sync_from_registry.py
```

This updates:
- `README.md` tools table, descriptions, and stats
- `CLAUDE.md` cataloged tools and totals
- `docs/index.html` embedded registry, tools table rows, stack links, and counts
- `docs/search-index.json` (names for the new tool's skills and MCP tools appear after `python site-template/aggregate_search.py --clone`, which also updates the copy embedded in `docs/index.html`, so the sync check stays clean in either order)

Confirm the sync check is clean:

```bash
python scripts/sync_from_registry.py --check
```

Exit code 0 and message `registry sync: ok` means you are good.

## Step 7: Commit and open the PR

A registry addition is a `feat:` change, and this repo requires a `VERSION` bump for every `feat:` or `fix:` PR (registry additions are a MINOR bump). Bump it, then commit everything the sync touched:

```bash
python - <<'PY'
from pathlib import Path
major, minor, _ = Path("VERSION").read_text().strip().split(".")
Path("VERSION").write_text(f"{major}.{int(minor) + 1}.0\n")
PY
git add VERSION registry.json README.md CLAUDE.md docs/
git commit -s -m "feat: add Cloudflare Developer Tools to registry"
git push -u origin feat/register-cloudflare
gh pr create \
  --title "feat: add Cloudflare Developer Tools to registry" \
  --body "Registers the Cloudflare Workers and Pages tool. Status: beta. 6 skills, 4 rules, 20 MCP tools."
```

`git add docs/` picks up everything the sync can rewrite (`docs/index.html`, `docs/search-index.json`, `docs/robots.txt`, `docs/sitemap.xml`).

## Step 8: Address review and merge

The PR must pass the 8 required checks (names as shown on the PR):

| Check | What it verifies |
|-------|------------------|
| `Validate registry.json` | `scripts/validate_registry.py` accepts the whole registry |
| `Validate docs site` | The catalog page's structure, embedded JSON and inline scripts (`scripts/check_docs_site.py`) |
| `Validate scaffold` | Scaffold output still renders and passes born-green checks |
| `Registry sync check` | Derived artifacts match `registry.json` |
| `Public-repo safety scan` | No leaked secrets, emails, local paths, or unsafe DOM sinks |
| `feat/fix commits require VERSION bump` | The `VERSION` bump from Step 7 |
| `CodeQL` | Python security scan |
| `Run drift_check tests` | `ruff check` and the test suite on Python 3.11 to 3.13 |

No status check enforces DCO sign-off; the maintainer checks the `Signed-off-by:` trailers at review, so sign off every commit (`git commit -s`). Fix any failures and push the fix commit signed off. No approving review is required (solo-maintainer repo); once every check is green, a maintainer merges with squash. Merging a `VERSION` bump cuts a meta-repo release.

## Step 9: Update the GitHub About section

After merge, locally:

```bash
git checkout main
git pull
python scripts/sync_from_registry.py --about
```

Copy the printed `gh repo edit ...` command and run it. This updates the directory's About section with the new aggregate stats.

## Step 10: Verify the catalog site

Visit https://tmhsdigital.github.io/Developer-Tools-Directory/ and confirm the new row appears in the tools table. The Pages deploy runs automatically on merge to `main` when `registry.json`, `docs/`, or `assets/` changes.

## Common mistakes

| Mistake | Fix |
|---------|-----|
| Edited README tables manually | Run the sync script; CI will block merge otherwise |
| Forgot `git commit -s` | `git commit --amend -s --no-edit && git push --force-with-lease` |
| Added entry with wrong `type` | Only `cursor-plugin` or `mcp-server` are accepted |
| Counted `skills` as a string `"6"` | Must be an integer |
| Set `status: active` without meeting graduation criteria | Start at `experimental` (the scaffold default) and move to `beta` once the repo has a release tag and a docs site; see [`standards/lifecycle.md`](../../standards/lifecycle.md) |
| Left placeholder business email in scaffold output | Update `--author-email` or let CI's leak scan catch it |

## Timeline

A typical new-tool PR from scaffold to merged directory entry takes one day of focused work:

- 1-2 hours: scaffold, push, populate skills
- 2-3 hours: write rules, MCP tools, tests
- 1 hour: cut release, verify Pages deploy
- 30 min: open registry PR, address review, merge
- 15 min: refresh About section
