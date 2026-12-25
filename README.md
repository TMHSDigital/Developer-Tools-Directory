<div align="center">
 <img src="assets/logo.png" alt="Developer Tools Directory" width="120" />
</div>

<h1 align="center">Developer Tools Directory</h1>

<p align="center">
 <strong>Centralized catalog, standards, and scaffolding for TMHSDigital Cursor IDE plugins, MCP servers, and developer tools.</strong>
</p>

<p align="center">
 <a href="https://tmhsdigital.github.io/Developer-Tools-Directory/"><img src="https://img.shields.io/badge/catalog-live-7c3aed" alt="Catalog" /></a>
 <a href="LICENSE"><img src="https://img.shields.io/badge/license-CC--BY--NC--ND--4.0-green" alt="License: CC BY-NC-ND 4.0" /></a>
 <a href="https://github.com/TMHSDigital/Developer-Tools-Directory/stargazers"><img src="https://img.shields.io/github/stars/TMHSDigital/Developer-Tools-Directory?style=flat" alt="GitHub stars" /></a>
 <a href="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/validate.yml"><img src="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/validate.yml/badge.svg" alt="Validate" /></a>
 <a href="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/pages.yml"><img src="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/pages.yml/badge.svg" alt="Pages" /></a>
 <a href="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/codeql.yml"><img src="https://github.com/TMHSDigital/Developer-Tools-Directory/actions/workflows/codeql.yml/badge.svg" alt="CodeQL" /></a>
 <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11+-3776ab?logo=python&logoColor=white" alt="Python 3.11+" /></a>
 <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome" /></a>
 <a href="https://github.com/sponsors/TMHSDigital"><img src="https://img.shields.io/badge/sponsor-%E2%9D%A4-EA4AAA?logo=githubsponsors&logoColor=white" alt="Sponsor" /></a>
</p>

<p align="center">
 <a href="#tools">Tools</a> &bull;
 <a href="#standards">Standards</a> &bull;
 <a href="#scaffold-generator">Scaffold</a> &bull;
 <a href="https://tmhsdigital.github.io/Developer-Tools-Directory/">Catalog Site</a>
</p>

---

<!-- registry:stats:start -->
<p align="center">
 17 repos &nbsp;&bull;&nbsp; 204 skills &nbsp;&bull;&nbsp; 97 rules &nbsp;&bull;&nbsp; 520 MCP tools
</p>
<!-- registry:stats:end -->

## How It Works

```mermaid
flowchart LR
    A["registry.json\n(source of truth)"] --> B["GitHub Pages\ncatalog site"]
    A --> C["README tables\n(below)"]
    D["scaffold/\ncreate-tool.py"] --> E["New repo with\nall standards"]
    F["standards/\n(conventions)"] --> D
    G["site-template/\nbuild_site.py"] --> H["Tool repo\nGitHub Pages"]
```

**Registry** tracks every tool repo. **Standards** document conventions for CI/CD, folder structure, manifests, and versioning. **Scaffold** generates new repos that follow those standards automatically. **Site template** provides a shared build system for tool repo GitHub Pages sites.

## Tools

<!-- registry:tools:start -->
| Tool | Type | Skills | Rules | MCP&nbsp;Tools | Links |
|:-----|:-----|-------:|------:|------:|:------|
| **CFX Developer Tools** | Plugin | 10 | 6 | 11 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/CFX-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/CFX-Developer-Tools/) |
| **Unity Developer Tools** | Plugin | 18 | 8 | 5 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Unity-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Unity-Developer-Tools/) |
| **Docker Developer Tools** | Plugin | 17 | 10 | 150 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Docker-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Docker-Developer-Tools/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/docker-mcp) |
| **Home Lab Developer Tools** | Plugin | 22 | 11 | 57 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Home-Lab-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Home-Lab-Developer-Tools/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/homelab-mcp) |
| **Mobile App Developer Tools** | Plugin | 43 | 12 | 36 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Mobile-App-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Mobile-App-Developer-Tools/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/mobile-mcp) |
| **Plaid Developer Tools** | Plugin | 17 | 7 | 30 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Plaid-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Plaid-Developer-Tools/) |
| **Monday Developer Tools** | Plugin | 21 | 8 | 44 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Monday-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Monday-Developer-Tools/) |
| **Steam Developer Tools** | Plugin | 30 | 9 | 26 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Steam-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Steam-Developer-Tools/) |
| **Steam MCP Server** | MCP Server | - | - | 45 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/steam-mcp) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/steam-mcp) |
| **Developer Tools MCP** | MCP Server | - | - | 7 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Developer-Tools-MCP) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Developer-Tools-MCP/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/devtools-mcp) |
| **CFX MCP** | MCP Server | - | - | 5 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/cfx-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/cfx-mcp/) |
| **Blender Developer Tools** | Plugin | 26 | 26 | 0 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/Blender-Developer-Tools) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/Blender-Developer-Tools/) |
| **Local AI MCP** | MCP Server | - | - | 22 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/local-ai-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/local-ai-mcp/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/local-ai-mcp) |
| **Screencast MCP** | MCP Server | - | - | 63 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/screencast-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/screencast-mcp/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/screencast-mcp) |
| **Tailscale MCP** | MCP Server | - | - | 6 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/tailscale-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/tailscale-mcp/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/tailscale-mcp) |
| **Godot Correctness MCP** | MCP Server | - | - | 12 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/godot-correctness-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/godot-correctness-mcp/) [![npm](https://img.shields.io/badge/npm-cb3837?logo=npm&logoColor=white)](https://www.npmjs.com/package/@tmhs/godot-correctness-mcp) |
| **Bounty Radar MCP** | MCP Server | - | - | 1 | [![Repo](https://img.shields.io/badge/repo-blue?logo=github)](https://github.com/TMHSDigital/bounty-radar-mcp) [![Docs](https://img.shields.io/badge/docs-7c3aed)](https://tmhsdigital.github.io/bounty-radar-mcp/) |
<!-- registry:tools:end -->

<details>
<summary>Tool descriptions</summary>

&nbsp;

<!-- registry:descriptions:start -->
| Tool | Description |
|:-----|:------------|
| **CFX Developer Tools** | AI-powered Cursor IDE plugin for FiveM and RedM resource development |
| **Unity Developer Tools** | Cursor IDE plugin for Unity game development with URP, HDRP, and Built-in render pipeline support |
| **Docker Developer Tools** | Cursor IDE plugin for Docker workflows with container management, Compose, and Dockerfile support |
| **Home Lab Developer Tools** | Home lab and Raspberry Pi workflows for Cursor with Docker Compose, monitoring, DNS, networking, and security |
| **Mobile App Developer Tools** | Cursor plugin for mobile app development with React Native, Expo, and Flutter support |
| **Plaid Developer Tools** | Cursor plugin and MCP companion for building on the Plaid API |
| **Monday Developer Tools** | Cursor IDE plugin for Monday.com with boards, items, sprints, docs, dashboards, and GraphQL |
| **Steam Developer Tools** | Steam and Steamworks integration for Cursor IDE for game developers, modders, and power users |
| **Steam MCP Server** | MCP server for Steam and Steamworks APIs with store data, player stats, reviews, achievements, and workshop tools |
| **Developer Tools MCP** | MCP server providing agent-callable read and write access to the TMHSDigital developer-tools ecosystem: registry, fleet status, drift checking, and standards management |
| **CFX MCP** | MCP server providing agent-callable tools for CFX/FiveM resource development, server management, and community platform integration. |
| **Blender Developer Tools** | Cursor and Claude Code skills, rules, snippets, and templates for Blender Python add-on and scripting development |
| **Local AI MCP** | Unified MCP server for managing local model runtimes (Ollama, LM Studio, and more): provider-agnostic discovery, lifecycle, hardware-fit, and delegated inference. |
| **Screencast MCP** | MCP server for Windows screen recording, frame sampling, and minimal ffmpeg edits (capture, watch, trim/concat/convert). |
| **Tailscale MCP** | MCP server for safe programmatic access to the local Tailscale daemon: tailnet discovery, SSH config generation, port sharing via Serve/Funnel, and latency matrices. |
| **Godot Correctness MCP** | Offline static correctness for Godot 4.x GDScript projects: anti-pattern linting via tree-sitter, cross-version API lookup and diff (4.4/4.5), and scene/resource/registry validation. Headless, offline, CI-first. |
| **Bounty Radar MCP** | Paid MCP server exposing a GitHub bounty radar tool. One tool, github_bounty_radar, priced at $0.05 USDC on Base and settled over x402 via the CDP facilitator. |
<!-- registry:descriptions:end -->

</details>

## Standards

Documented conventions for building new developer tools. All docs in [`standards/`](standards/).

| Standard | Summary |
|:---------|:--------|
| [Folder Structure](standards/folder-structure.md) | Canonical repo layout for plugins and MCP servers |
| [Plugin Manifest](standards/plugin-manifest.md) | `.cursor-plugin/plugin.json` specification and required fields |
| [CI/CD](standards/ci-cd.md) | GitHub Actions workflows every repo must have |
| [GitHub Pages](standards/github-pages.md) | Documentation site setup (static HTML or MkDocs Material) |
| [Commit Conventions](standards/commit-conventions.md) | Conventional commits and version bumping rules |
| [README Template](standards/readme-template.md) | Standard README structure and required sections |
| [AGENTS.md Template](standards/agents-template.md) | AI agent guidance file structure |
| [Versioning](standards/versioning.md) | Semver, bump-in-the-PR versioning, and tag-only release flow |
| [Release-doc-sync](standards/release-doc-sync.md) | Composite action contract for keeping CHANGELOG, CLAUDE, and ROADMAP in sync in legacy commit-on-release repos |
| [Born-Green Contract](standards/born-green-contract.md) | Acceptance criterion every repo generator must satisfy |
| [Testing](standards/testing.md) | Test frameworks, coverage bar, and CI wiring |
| [Skills](standards/skills.md) | `SKILL.md` structure and frontmatter |
| [Rules](standards/rules.md) | `.mdc` structure, globs, and the secrets rule pattern |
| [MCP Server](standards/mcp-server.md) | Tool naming, runtime, transport, destructive ops |
| [Security](standards/security.md) | Disclosure, secrets handling, workflow supply chain |
| [Licensing](standards/licensing.md) | DCO + inbound license grant model |
| [Scope](standards/scope.md) | What belongs in the directory and what does not |
| [Lifecycle](standards/lifecycle.md) | Tool status transitions |
| [Writing Style](standards/writing-style.md) | Prose conventions across all repos |

<details>
<summary>Core principles</summary>

&nbsp;

1. **Derived artifacts are generated, not edited** - `registry.json` is the single source of truth. README tables, catalog site, and About section are emitted from it.
2. **Single branch** - All repos use `main` only. No develop, staging, or release branches.
3. **Conventional commits** - Every commit follows the conventional format. Commit types guide the version bump the author makes in the PR; release workflows only tag it.
4. **AI-agent friendly** - Every repo includes `AGENTS.md` and `.cursorrules`. Standards are written so an agent can apply them without guessing.
5. **Inbound DCO, outbound CC-BY-NC-ND-4.0** - See [`standards/licensing.md`](standards/licensing.md).
6. **Scope gate** - Tools must be developer-facing, Cursor or MCP native, and actively maintained. See [`standards/scope.md`](standards/scope.md).
7. **Lifecycle transitions are explicit** - Tools move through documented states. See [`standards/lifecycle.md`](standards/lifecycle.md).

</details>

## Scaffold Generator

Generate a fully standards-compliant repository from the command line.

**Prerequisites:**

<a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11+-3776ab?logo=python&logoColor=white" alt="Python 3.11+" /></a> <a href="https://pypi.org/project/Jinja2/"><img src="https://img.shields.io/badge/Jinja2-3.1+-b41717?logo=jinja&logoColor=white" alt="Jinja2 3.1+" /></a>

```bash
pip install -r requirements.txt
```

```bash
python scaffold/create-tool.py \
  --name "Unreal Developer Tools" \
  --description "Cursor plugin for Unreal Engine development" \
  --skills 5 \
  --rules 3
```

> **Registration is on by default.** Without `--no-register`, the scaffold validates the new entry, appends it to `registry.json` as `experimental`, and regenerates `README.md`, `CLAUDE.md`, and the catalog site. Commit those files with the new repo's catalog PR. For a throwaway or test run, pass `--no-register`.

<details>
<summary>All options</summary>

&nbsp;

| Flag | Required | Default | Description |
|:-----|:---------|:--------|:------------|
| `--name` | Yes | -- | Display name (e.g., "Unreal Developer Tools") |
| `--description` | Yes | -- | One-line description |
| `--slug` | No | auto | Kebab-case identifier (derived from name) |
| `--type` | No | `cursor-plugin` | `cursor-plugin` or `mcp-server` |
| `--mcp-server` | No | false | cursor-plugin only: add a Python MCP server under `mcp-server/` (`--type mcp-server` already generates a TypeScript server) |
| `--deployed-service` | No | false | mcp-server only: a deployed HTTP service with no npm package (omits `publish.yml`) |
| `--skills N` | No | 0 | Number of placeholder skill directories |
| `--rules N` | No | 0 | Number of placeholder rule files |
| `--license` | No | `cc-by-nc-nd-4.0` | `cc-by-nc-nd-4.0`, `mit`, or `apache-2.0` |
| `--output` | No | `output` | Output directory (the repo is created inside it) |
| `--author-name` | No | `TMHSDigital` | Author name for manifests |
| `--author-email` | No | `contact@users.noreply.github.com` | Author email for manifests |
| `--status` | No | `experimental` | Catalog status for the new entry: `experimental` or `beta` |
| `--category` | No | `developer-tooling` | Catalog filter category |
| `--topics` | No | `<type>,developer-tools` | Comma-separated catalog topics |
| `--no-register` | No | off | Do not add the repo to `registry.json` (throwaway or test runs) |
| `--registry-root` | No | this repo | Directory whose `registry.json` and derived files registration updates |

</details>

<details>
<summary>What it generates</summary>

&nbsp;

Both types:

- Docs: `AGENTS.md`, `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `ROADMAP.md`, `LICENSE`
- Config: `.cursorrules`, `.gitignore`, `.gitattributes`, `site.json`, `mcp-tools.json`, `.github/dependabot.yml`
- Workflows: `release.yml`, `pages.yml`, `stale.yml`, `drift-check.yml`, `label-sync.yml`

cursor-plugin:

- `.cursor-plugin/plugin.json` (the version source of truth), `skills/`, `rules/`
- `validate.yml` (structure, content, counts, and version consistency)
- The docs site is built in CI by `pages.yml` from the shared site template
- With `--mcp-server`: `mcp-server/server.py`, `requirements.txt`, `tools/`, `data/`, and `.cursor/mcp.json`

mcp-server:

- A buildable TypeScript server: `package.json` (version source of truth), `tsconfig.json`, `src/index.ts`, `src/server.ts`, and a vitest test
- `ci.yml` (build and test on Node 22 and 24), `publish.yml` (npm with provenance; omitted with `--deployed-service`)
- `docs/index.html` (static docs site)

Generated repos pass their own CI on first push; see [`standards/born-green-contract.md`](standards/born-green-contract.md).

</details>

## Project Structure

```
Developer-Tools-Directory/
  .github/
    actions/               Composite actions tool repos consume (drift-check, release-doc-sync)
    workflows/             CI/CD (validate, pages, release, release-drafter, sync, drift-check,
                           fleet-counts, catalog-refresh, stale, codeql, dependency-review,
                           label-sync)
    release-drafter.yml    Release notes category config
  assets/                  Logo
  docs/                    GitHub Pages catalog site
  scaffold/                Repo generator + Jinja2 templates
  site-template/           Shared GitHub Pages build system for tool repos
    build_site.py          Reads plugin.json, skills/, rules/, mcp-tools.json -> index.html
    template.html.j2       Jinja2 HTML template with configurable branding
    fonts/                 Self-hosted Inter + JetBrains Mono woff2, with their OFL licenses
    SETUP-PROMPT.md        Copy-paste prompt for applying template to a repo
  scripts/                 sync_from_registry.py, validate_registry.py, check_fleet_about.py,
                           register_tool.py, drift_check/ (fleet drift checker), release_doc_sync/
  standards/               Convention documentation (index in standards/README.md)
  tests/                   pytest suite (pip install -r requirements-test.txt && python -m pytest)
  registry.json            Tool registry (source of truth)
  VERSION                  Meta-repo release version
  STANDARDS_VERSION        Standards version tool repos align with (drift-checked)
  AGENTS.md                AI agent guidance
  CLAUDE.md                Claude Code project docs
  .cursorrules             Cursor IDE agent rules
```

## Contributing

<p>
 <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/contributing-guide-blue" alt="Contributing Guide" /></a>
 <a href="CODE_OF_CONDUCT.md"><img src="https://img.shields.io/badge/code%20of%20conduct-Contributor%20Covenant%202.1-4baaaa" alt="Code of Conduct" /></a>
 <a href="SECURITY.md"><img src="https://img.shields.io/badge/security-policy-red" alt="Security Policy" /></a>
</p>

Pull requests welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, how-to guides, and PR process.

## License

<a href="LICENSE"><img src="https://img.shields.io/badge/license-CC--BY--NC--ND--4.0-green" alt="License: CC BY-NC-ND 4.0" /></a>

Third-party assets keep their own licenses: the self-hosted Inter and JetBrains Mono fonts in `site-template/fonts/` and `docs/fonts/` are under the SIL Open Font License 1.1 (`OFL-Inter.txt`, `OFL-JetBrainsMono.txt` next to the font files). The site builder copies the whole folder, license files included, into every tool site.

The logo (`assets/logo.png`) was generated by the maintainer with an image model, as its embedded C2PA metadata records, and is covered by the repository license.

---

<p align="center">
 <strong>Built by <a href="https://github.com/TMHSDigital">TMHSDigital</a></strong>
</p>
