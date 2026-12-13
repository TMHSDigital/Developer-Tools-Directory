#!/usr/bin/env python3
"""Canonical scaffold-generation library for TMHSDigital developer tool repos.

This module holds the single, importable implementation of repo generation so
both the ``create-tool.py`` CLI and any second generator (e.g. the
Developer-Tools-MCP ``createTool`` path) can DELEGATE to one code path instead
of reimplementing it and drifting apart.

Public entrypoints:

* ``generate_repo(...)`` - render a complete repo of a given type into an
  output directory and (by default) register it in the meta catalog.
* ``build_registry_entry(...)`` - build a schema-valid ``registry.json`` entry
  for a generated repo.
* ``register_in_registry(...)`` - append an entry to a registry and regenerate
  the derived artifacts via ``sync_from_registry.sync_all`` (one sync path).

The born-green acceptance contract these must satisfy is documented in
``standards/born-green-contract.md``.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Optional

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
except ImportError:  # pragma: no cover - environment guard
    raise SystemExit("Error: Jinja2 is required. Install it with: pip install Jinja2")


SCAFFOLD_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SCAFFOLD_DIR / "templates"
META_ROOT = SCAFFOLD_DIR.parent
STANDARDS_VERSION_FILE = META_ROOT / "STANDARDS_VERSION"
VERSION_FILE = META_ROOT / "VERSION"

LICENSE_FILES = {
    "cc-by-nc-nd-4.0": "CC-BY-NC-ND-4.0",
    "mit": "MIT",
    "apache-2.0": "Apache-2.0",
}

SPDX = dict(LICENSE_FILES)

# Single source of truth for GitHub Action majors in generated workflows,
# matching the meta-repo's own .github/workflows. Rendered workflow files are
# normalized to these pins, and tests assert the template literals agree
# (DTD#122). Bump here when the meta-repo moves to a new major.
ACTION_PINS = {
    "actions/checkout": "v7",
    "actions/setup-node": "v7",
    "actions/setup-python": "v7",
    "actions/configure-pages": "v6",
    "actions/upload-pages-artifact": "v5",
    "actions/deploy-pages": "v5",
    "actions/stale": "v11",
    "actions/upload-artifact": "v7",
    "actions/download-artifact": "v8",
}
NODE_MATRIX = (22, 24)
NODE_ENGINES = ">=22.0.0"

_USES_RE = re.compile(r"(uses:\s*)(actions/[A-Za-z0-9_.-]+)@v\d+(?=\s|$)", re.MULTILINE)


def apply_action_pins(content: str) -> str:
    """Rewrite ``uses: actions/<name>@vN`` to the pinned major."""
    def _sub(m: "re.Match[str]") -> str:
        pin = ACTION_PINS.get(m.group(2))
        return f"{m.group(1)}{m.group(2)}@{pin}" if pin else m.group(0)
    return _USES_RE.sub(_sub, content)

DEFAULT_AUTHOR_NAME = "TMHSDigital"
DEFAULT_AUTHOR_EMAIL = "contact@users.noreply.github.com"
REPO_OWNER = "TMHSDigital"


class ScaffoldError(Exception):
    """Raised for any unrecoverable generation/registration error.

    The CLI catches this and exits non-zero; library callers handle it.
    """


def slugify(name: str) -> str:
    """Kebab-case ASCII slug for ``name``.

    Accented Latin letters fold to their base letter (NFKD, combining marks
    dropped) instead of becoming separators. Raises ScaffoldError when
    nothing usable is left (for example an all non-Latin name).
    """
    folded = unicodedata.normalize("NFKD", name)
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower().strip()).strip("-")
    if not slug:
        raise ScaffoldError(
            f"could not derive a slug from name {name!r}; pass --slug "
            f"with a kebab-case ASCII slug"
        )
    return slug


# A release VERSION may carry a semver prerelease and build metadata
# (1.21.0-rc1, 1.21.0+build.5): release.yml publishes those as GitHub
# prereleases (#185). STANDARDS_VERSION stays strict X.Y.Z.
_STRICT_SEMVER = r"\d+\.\d+\.\d+"
_RELEASE_SEMVER = r"(\d+\.\d+\.\d+)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?"


def _read_semver(path: Path, purpose: str, pattern: str = _STRICT_SEMVER) -> str:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise ScaffoldError(
            f"{path.name} not found at {path}. The scaffold must run from a "
            f"working copy of Developer-Tools-Directory."
        ) from exc
    except OSError as exc:
        raise ScaffoldError(f"could not read {path}: {exc}") from exc
    if not re.fullmatch(pattern, raw):
        raise ScaffoldError(
            f"{path.name} contents {raw!r} are not a valid semver string; "
            f"refusing to {purpose} from a malformed value."
        )
    return raw


def read_standards_version() -> str:
    """Read meta STANDARDS_VERSION. New repos are pre-aligned with it."""
    return _read_semver(STANDARDS_VERSION_FILE, "emit a standards-version marker")


def read_meta_version() -> tuple[int, int, int]:
    """Read meta VERSION as (major, minor, patch). Action pins derive from it.

    A prerelease or build suffix is accepted and dropped: the pins use the
    MAJOR.MINOR of the core version (#301).
    """
    raw = _read_semver(VERSION_FILE, "derive workflow action pins", _RELEASE_SEMVER)
    core = re.fullmatch(_RELEASE_SEMVER, raw).group(1)
    major, minor, patch = (int(x) for x in core.split("."))
    return major, minor, patch


def _json_str(value: Any) -> str:
    """A complete JSON (and Python) string literal, quotes included."""
    return json.dumps(str(value), ensure_ascii=False)


def _json_inner(value: Any) -> str:
    """JSON string escaping without the surrounding quotes, for values
    interpolated inside a larger string literal."""
    return json.dumps(str(value), ensure_ascii=False)[1:-1]


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        keep_trailing_newline=True,
        lstrip_blocks=True,
        trim_blocks=True,
        # HTML templates escape every value; other formats use the explicit
        # json_str / json_inner filters below (DTD#103).
        autoescape=select_autoescape(enabled_extensions=("html.j2",), default=False),
    )
    env.filters["json_str"] = _json_str
    env.filters["json_inner"] = _json_inner
    return env


def render_template(env: Environment, template_name: str, context: dict) -> str:
    content = env.get_template(template_name).render(**context)
    if template_name.endswith((".yml.j2", ".yaml.j2")):
        content = apply_action_pins(content)
    return content


def write_file(base: Path, rel_path: str, content: str, *, verbose: bool = True) -> None:
    full = base / rel_path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8", newline="\n")
    if verbose:
        print(f"  created {rel_path}")


def build_context(
    *,
    name: str,
    slug: str,
    description: str,
    repo_type: str,
    has_mcp: bool,
    skill_names: list[str],
    rule_names: list[str],
    license_key: str,
    author_name: str,
    author_email: str,
    deployed_service: bool = False,
) -> dict[str, Any]:
    standards_version = read_standards_version()
    meta_major, meta_minor, meta_patch = read_meta_version()
    return {
        "name": name,
        "slug": slug,
        "description": description,
        "type": repo_type,
        "has_mcp": has_mcp,
        "skills": skill_names,
        "rules": rule_names,
        "skill_count": len(skill_names),
        "rule_count": len(rule_names),
        "license_spdx": SPDX[license_key],
        "license_key": license_key,
        "author_name": author_name,
        "author_email": author_email,
        "repo_owner": REPO_OWNER,
        "repo_name": slug,
        "standards_version": standards_version,
        "meta_major": meta_major,
        "meta_minor": meta_minor,
        "meta_patch": meta_patch,
        "meta_version": f"{meta_major}.{meta_minor}.{meta_patch}",
        "year": datetime.datetime.now(datetime.timezone.utc).year,
        "deployed_service": deployed_service,
    }


def _skill_content(skill: str, standards_version: str) -> str:
    title = skill.replace("-", " ").title()
    # Frontmatter and the Trigger section follow standards/skills.md (#178).
    return (
        f"---\nname: {skill}\n"
        "description: TODO - describe this skill\n"
        f"standards-version: {standards_version}\n"
        f"---\n\n# {title}\n\nTODO: Add skill content here.\n\n"
        "## Trigger\n\n"
        '- "TODO: a natural-language request that should invoke this skill"\n'
    )


def _rule_content(rule: str, standards_version: str) -> str:
    title = rule.replace("-", " ").title()
    # standards/rules.md: avoid globs that match every file. The placeholder
    # starts with an empty scope, so it applies nowhere until it is filled in.
    return (
        "---\ndescription: TODO - describe this rule\n"
        "globs: []\n"
        "alwaysApply: false\n"
        f"standards-version: {standards_version}\n"
        f"---\n\n# {title}\n\nTODO: Add rule content here, then set `globs` to the files it covers"
        " (for example `**/*.ts`), or `alwaysApply: true` for a repo-wide convention.\n"
    )


def _render_repo(output_dir: Path, ctx: dict, *, verbose: bool) -> None:
    env = _env()
    repo_type = ctx["type"]
    has_mcp = ctx["has_mcp"]

    if repo_type == "cursor-plugin":
        write_file(output_dir, ".cursor-plugin/plugin.json", render_template(env, "plugin.json.j2", ctx), verbose=verbose)

    # Workflows: type-specific set matching standards/drift-checker.config.json
    # plus the two optional-for-both workflows (pages, label-sync). mcp-server
    # repos do NOT get cursor-plugin-specific validate.yml / release.yml.
    if repo_type == "mcp-server":
        if ctx.get("deployed_service"):
            write_file(
                output_dir,
                ".drift-check.json",
                json.dumps({"archetype": "deployed-service"}, indent=2) + "\n",
                verbose=verbose,
            )
        else:
            write_file(output_dir, ".github/workflows/publish.yml", render_template(env, "publish.yml.j2", ctx), verbose=verbose)
        write_file(output_dir, ".github/workflows/ci.yml", render_template(env, "ci.yml.j2", ctx), verbose=verbose)
        write_file(output_dir, ".github/workflows/release.yml", render_template(env, "release.mcp.yml.j2", ctx), verbose=verbose)
        write_file(output_dir, ".github/workflows/pages.yml", render_template(env, "pages.mcp.yml.j2", ctx), verbose=verbose)
    else:
        write_file(output_dir, ".github/workflows/validate.yml", render_template(env, "validate.yml.j2", ctx), verbose=verbose)
        write_file(output_dir, ".github/workflows/release.yml", render_template(env, "release.yml.j2", ctx), verbose=verbose)
        write_file(output_dir, ".github/workflows/pages.yml", render_template(env, "pages.yml.j2", ctx), verbose=verbose)
    write_file(output_dir, ".github/workflows/stale.yml", render_template(env, "stale.yml.j2", ctx), verbose=verbose)
    write_file(output_dir, ".github/workflows/drift-check.yml", render_template(env, "drift-check.yml.j2", ctx), verbose=verbose)
    write_file(output_dir, ".github/workflows/label-sync.yml", render_template(env, "label-sync.yml.j2", ctx), verbose=verbose)

    write_file(output_dir, ".github/dependabot.yml", render_template(env, "dependabot.yml.j2", ctx), verbose=verbose)

    for rel, tmpl in (
        ("README.md", "README.md.j2"),
        ("AGENTS.md", "AGENTS.md.j2"),
        ("CLAUDE.md", "CLAUDE.md.j2"),
        ("CONTRIBUTING.md", "CONTRIBUTING.md.j2"),
        ("CHANGELOG.md", "CHANGELOG.md.j2"),
        ("CODE_OF_CONDUCT.md", "CODE_OF_CONDUCT.md.j2"),
        ("SECURITY.md", "SECURITY.md.j2"),
        ("ROADMAP.md", "ROADMAP.md.j2"),
        ("LICENSE", "LICENSE.j2"),
        (".cursorrules", "cursorrules.j2"),
        (".gitignore", "gitignore.j2"),
        (".gitattributes", "gitattributes.j2"),
        ("site.json", "site.json.j2"),
        ("mcp-tools.json", "mcp-tools.json.j2"),
    ):
        write_file(output_dir, rel, render_template(env, tmpl, ctx), verbose=verbose)

    (output_dir / "assets").mkdir(parents=True, exist_ok=True)
    (output_dir / "assets" / ".gitkeep").touch()

    if repo_type == "mcp-server":
        write_file(output_dir, "package.json", render_template(env, "package.json.j2", ctx), verbose=verbose)
        write_file(output_dir, "docs/index.html", render_template(env, "docs/index.mcp.html.j2", ctx), verbose=verbose)
        # A minimal TypeScript server that builds and tests green, so the
        # generated ci.yml passes on first push (born-green clause C7).
        for rel, tmpl in (
            ("tsconfig.json", "mcp-ts/tsconfig.json.j2"),
            ("src/index.ts", "mcp-ts/index.ts.j2"),
            ("src/server.ts", "mcp-ts/server.ts.j2"),
            ("src/__tests__/server.test.ts", "mcp-ts/server.test.ts.j2"),
        ):
            write_file(output_dir, rel, render_template(env, tmpl, ctx), verbose=verbose)

    standards_version = ctx["standards_version"]
    for skill in ctx["skills"]:
        write_file(output_dir, f"skills/{skill}/SKILL.md", _skill_content(skill, standards_version), verbose=verbose)
    for rule in ctx["rules"]:
        write_file(output_dir, f"rules/{rule}.mdc", _rule_content(rule, standards_version), verbose=verbose)

    (output_dir / "tests").mkdir(parents=True, exist_ok=True)
    (output_dir / "tests" / ".gitkeep").touch()

    if has_mcp:
        write_file(output_dir, "mcp-server/server.py", render_template(env, "mcp-server/server.py.j2", ctx), verbose=verbose)
        write_file(output_dir, "mcp-server/requirements.txt", render_template(env, "mcp-server/requirements.txt.j2", ctx), verbose=verbose)
        (output_dir / "mcp-server" / "tools").mkdir(parents=True, exist_ok=True)
        (output_dir / "mcp-server" / "tools" / ".gitkeep").touch()
        (output_dir / "mcp-server" / "data").mkdir(parents=True, exist_ok=True)
        (output_dir / "mcp-server" / "data" / ".gitkeep").touch()
        write_file(output_dir, ".cursor/mcp.json", render_template(env, "mcp-server/mcp.json.j2", ctx), verbose=verbose)


def _resolve_repo_type(output_dir: Path, intended: str) -> str:
    """Resolve the repo type from the generated tree using the SAME positive
    marker detector the drift checker uses, so the registry entry's type
    matches what CI will see. Falls back to ``intended`` if the detector
    cannot be imported (e.g. delegated generator without scripts/ on path)."""
    try:
        if str(META_ROOT) not in sys.path:
            sys.path.insert(0, str(META_ROOT))
        from scripts.drift_check.snapshot import _detect_repo_type  # type: ignore
    except Exception:
        return intended
    detected = _detect_repo_type(output_dir)
    if detected == "unknown":
        raise ScaffoldError(
            f"generated repo at {output_dir} classifies as 'unknown'; the "
            f"positive type marker for {intended!r} was not written. This is a "
            f"born-unknown bug - see standards/born-green-contract.md."
        )
    return detected


# Statuses a freshly generated repo may be registered with. A new repo is
# unreleased (experimental); beta needs a release tag and a deployed docs
# site, and lifecycle.md forbids skipping straight to active.
REGISTRATION_STATUSES = ("experimental", "beta")


def _validator():
    """The registry validator from scripts/validate_registry.py (one source
    of truth for categories, scope and schema)."""
    if str(META_ROOT) not in sys.path:
        sys.path.insert(0, str(META_ROOT))
    from scripts import validate_registry  # type: ignore

    return validate_registry


def build_registry_entry(
    *,
    name: str,
    slug: str,
    description: str,
    repo_type: str,
    skill_count: int,
    rule_count: int,
    license_key: str,
    deployed_service: bool = False,
    status: str = "experimental",
    category: Optional[str] = None,
    topics: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Build a schema-valid registry.json entry for a generated repo.

    Mirrors the schema enforced by validate.yml. Intentionally has NO
    ``version`` field (removed in PR #73). Counts reflect generated content;
    a fresh repo has no MCP tools yet so ``mcpTools`` is 0.
    """
    return make_entry(
        name=name,
        repo=f"{REPO_OWNER}/{slug}",
        slug=slug,
        description=description,
        repo_type=repo_type,
        homepage=f"https://{REPO_OWNER.lower()}.github.io/{slug}/",
        skills=skill_count,
        rules=rule_count,
        mcp_tools=0,
        topics=list(topics) if topics else [repo_type, "developer-tools"],
        status=status,
        license_id=SPDX[license_key],
        category=category,
        pages_type="static",
        has_ci=True,
        archetype="deployed-service" if deployed_service else None,
        npm=f"{_validator().NPM_SCOPE}{slug}",
    )


def make_entry(
    *,
    name: str,
    repo: str,
    slug: str,
    description: str,
    repo_type: str,
    homepage: str,
    skills: int,
    rules: int,
    mcp_tools: int,
    topics: list[str],
    status: str,
    license_id: str,
    category: Optional[str] = None,
    language: Optional[str] = None,
    pages_type: str = "static",
    has_ci: bool = True,
    archetype: Optional[str] = None,
    npm: Optional[str] = None,
) -> dict[str, Any]:
    """Assemble a registry.json entry in the canonical field order.

    The one builder shared by the scaffold (``build_registry_entry``) and
    ``scripts/register_tool.py``, so defaults and the mcp-server npm /
    archetype rule live in one place. ``category`` defaults to the
    validator's DEFAULT_CATEGORY and ``language`` to TypeScript for
    mcp-servers, Python otherwise. For an mcp-server, ``archetype`` wins
    over ``npm`` (a deployed service has no npm package); both are ignored
    for other types.
    """
    entry: dict[str, Any] = {
        "name": name,
        "repo": repo,
        "slug": slug,
        "description": description,
        "type": repo_type,
        # Catalog filter chip (allowed values: CATEGORIES in
        # scripts/validate_registry.py); pass --category for a better fit.
        "category": category or _validator().DEFAULT_CATEGORY,
        "homepage": homepage,
        "skills": skills,
        "rules": rules,
        "mcpTools": mcp_tools,
        "extras": {},
        "topics": list(topics),
        "status": status,
        "language": language or ("TypeScript" if repo_type == "mcp-server" else "Python"),
        "license": license_id,
        "pagesType": pages_type,
        "hasCI": has_ci,
    }
    if repo_type == "mcp-server":
        if archetype:
            entry["archetype"] = archetype
        elif npm:
            entry["npm"] = npm
    return entry


def _check_not_registered(entries: list, slug: str, repo: str) -> None:
    for existing in entries:
        if existing.get("slug") == slug:
            raise ScaffoldError(
                f"registry already contains slug {slug!r}; refusing to "
                f"duplicate. Use --no-register or remove the existing entry."
            )
        # GitHub repo names are case-insensitive, and so is the validator.
        if str(existing.get("repo", "")).lower() == repo.lower():
            raise ScaffoldError(
                f"registry already contains repo {repo!r}; refusing to "
                f"duplicate."
            )


def _load_registry_entries(registry_root: Path) -> list:
    registry_path = registry_root / "registry.json"
    if not registry_path.is_file():
        raise ScaffoldError(f"registry.json not found at {registry_path}")
    try:
        entries = json.loads(registry_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScaffoldError(f"registry.json is not valid JSON: {exc}") from exc
    if not isinstance(entries, list):
        raise ScaffoldError("registry.json must be a JSON array")
    return entries


# Free-text inputs are escaped per output format, but these characters have
# no legitimate use in a display name and break YAML front matter, Markdown
# headings, or shell snippets in generated docs.
_NAME_FORBIDDEN = set('"<>`') | {chr(92)}  # chr(92) is a backslash
MAX_NAME_LEN = 80
MAX_DESCRIPTION_LEN = 300


def validate_inputs(*, name: str, description: str, author_name: str,
                    author_email: str, skills: int, rules: int) -> None:
    """Reject inputs that would produce broken or unsafe output (DTD#103)."""
    def _no_control(label: str, value: str) -> None:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ScaffoldError(f"{label} must not contain control characters or newlines")

    for label, value in (("name", name), ("description", description),
                         ("author name", author_name), ("author email", author_email)):
        _no_control(label, value)
    if not name.strip():
        raise ScaffoldError("name must not be empty")
    if len(name) > MAX_NAME_LEN:
        raise ScaffoldError(f"name must be at most {MAX_NAME_LEN} characters")
    bad = sorted(set(name) & _NAME_FORBIDDEN)
    if bad:
        raise ScaffoldError(f"name must not contain {' '.join(bad)}")
    if not description.strip():
        raise ScaffoldError("description must not be empty")
    if len(description) > MAX_DESCRIPTION_LEN:
        raise ScaffoldError(f"description must be at most {MAX_DESCRIPTION_LEN} characters")
    if skills < 0 or rules < 0:
        raise ScaffoldError("--skills and --rules must be zero or greater")


def register_in_registry(
    registry_root: Path,
    entry: dict[str, Any],
    *,
    run_sync: bool = True,
    verbose: bool = True,
) -> None:
    """Append ``entry`` to ``registry_root/registry.json`` and regenerate the
    derived artifacts via the shared ``sync_all`` code path.

    Refuses to register a slug or repo that already exists (idempotency
    guard: a re-run must not silently duplicate or clobber a catalog entry).
    """
    registry_path = registry_root / "registry.json"
    entries = _load_registry_entries(registry_root)

    _check_not_registered(entries, entry["slug"], entry["repo"])

    # Validate the whole registry as it would be written, before writing, so
    # registration can never produce a registry that fails the required
    # "Validate registry.json" check.
    errors = _validator().validate(entries + [entry])
    if errors:
        raise ScaffoldError(
            "refusing to register; registry.json would fail validation:\n  "
            + "\n  ".join(errors)
        )

    entries.append(entry)
    registry_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if verbose:
        print(f"  registered {entry['slug']} in {registry_path}")

    if run_sync:
        if str(META_ROOT) not in sys.path:
            sys.path.insert(0, str(META_ROOT))
        from scripts.sync_from_registry import sync_all  # type: ignore

        sync_all(registry_root, check=False)
        if verbose:
            print("  regenerated derived artifacts (README, CLAUDE, docs)")


def generate_repo(
    *,
    name: str,
    description: str,
    slug: Optional[str] = None,
    repo_type: str = "cursor-plugin",
    mcp_server: bool = False,
    skills: int = 0,
    rules: int = 0,
    license_key: str = "cc-by-nc-nd-4.0",
    output: str = "output",
    author_name: str = DEFAULT_AUTHOR_NAME,
    author_email: str = DEFAULT_AUTHOR_EMAIL,
    register: bool = True,
    registry_root: Optional[Path] = None,
    verbose: bool = True,
    deployed_service: bool = False,
    status: str = "experimental",
    category: Optional[str] = None,
    topics: Optional[list[str]] = None,
) -> Path:
    """Render a complete, standards-compliant repo and (by default) register
    it in the meta catalog. Returns the path to the generated repo.

    Setting ``register=False`` skips catalog registration (the rare
    deliberate case). ``registry_root`` overrides where registration writes
    (defaults to the meta-repo root); used by tests to target a temp catalog.
    """
    if repo_type not in ("cursor-plugin", "mcp-server"):
        raise ScaffoldError(f"unknown repo type: {repo_type!r}")
    if deployed_service and repo_type != "mcp-server":
        raise ScaffoldError("--deployed-service requires --type mcp-server")
    if license_key not in LICENSE_FILES:
        raise ScaffoldError(f"unknown license: {license_key!r}")
    if status not in REGISTRATION_STATUSES:
        raise ScaffoldError(
            f"status must be one of {', '.join(REGISTRATION_STATUSES)} for a new repo "
            f"(see standards/lifecycle.md); got {status!r}"
        )
    if category is not None and category not in _validator().CATEGORIES:
        raise ScaffoldError(
            f"category must be one of {', '.join(_validator().CATEGORIES)}; got {category!r}"
        )
    if mcp_server and repo_type == "mcp-server":
        # An mcp-server repo is already a TypeScript server; adding the
        # Python plugin-style server would mix runtimes (standards/mcp-server.md).
        raise ScaffoldError(
            "--mcp-server adds a Python MCP server to a cursor-plugin; it cannot "
            "be combined with --type mcp-server, which already generates a "
            "TypeScript server"
        )
    validate_inputs(
        name=name, description=description, author_name=author_name,
        author_email=author_email, skills=skills, rules=rules,
    )

    slug = slug or slugify(name)
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", slug):
        raise ScaffoldError(f"slug {slug!r} is not valid kebab-case")

    output_dir = Path(output) / slug
    if output_dir.exists():
        raise ScaffoldError(f"output directory already exists: {output_dir}")

    # Check the catalog before writing anything, so a duplicate does not
    # leave a fully rendered repo behind (DTD#123).
    if register:
        root = registry_root if registry_root is not None else META_ROOT
        _check_not_registered(
            _load_registry_entries(Path(root)), slug, f"{REPO_OWNER}/{slug}"
        )

    skill_names = [f"skill-{i + 1}" for i in range(skills)]
    # standards/rules.md: rule files are named <tool-slug>-<topic>.mdc.
    rule_names = [f"{slug}-topic-{i + 1}" for i in range(rules)]

    ctx = build_context(
        name=name,
        slug=slug,
        description=description,
        repo_type=repo_type,
        has_mcp=mcp_server,
        skill_names=skill_names,
        rule_names=rule_names,
        license_key=license_key,
        author_name=author_name,
        author_email=author_email,
        deployed_service=deployed_service,
    )

    if verbose:
        print(f"\nScaffolding '{name}' ({slug}) into {output_dir}\n")

    _render_repo(output_dir, ctx, verbose=verbose)

    # Resolve the type from the generated tree via the drift checker's
    # positive-marker detector; this both validates the marker was written
    # and pins the registry entry's type to what CI will detect.
    resolved_type = _resolve_repo_type(output_dir, repo_type)

    if register:
        root = registry_root if registry_root is not None else META_ROOT
        entry = build_registry_entry(
            name=name,
            slug=slug,
            description=description,
            repo_type=resolved_type,
            skill_count=len(skill_names),
            rule_count=len(rule_names),
            license_key=license_key,
            deployed_service=deployed_service,
            status=status,
            category=category,
            topics=topics,
        )
        register_in_registry(Path(root), entry, run_sync=True, verbose=verbose)

    return output_dir
