#!/usr/bin/env python3
"""Schema and consistency validation for registry.json.

Runs in CI (validate.yml) and is importable by tests. Exits 1 and prints
GitHub ``::error::`` annotations when any entry is invalid.

Usage:
  python scripts/validate_registry.py [path/to/registry.json]
  python scripts/validate_registry.py --base base-registry.json [--allow-lifecycle-override]

``--base`` also compares the registry with an earlier copy (CI passes the
pull request base's registry.json) and rejects removed entries and status
changes that standards/lifecycle.md does not allow (#320).
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMA: dict[str, type] = {
    "name": str,
    "repo": str,
    "slug": str,
    "description": str,
    "type": str,
    "homepage": str,
    "skills": int,
    "rules": int,
    "mcpTools": int,
    "extras": dict,
    "topics": list,
    "status": str,
    "language": str,
    "license": str,
    "pagesType": str,
    "hasCI": bool,
}
OPTIONAL: dict[str, type] = {
    "npm": str, "archetype": str, "category": str, "deprecation": dict,
}
# Fields that must never come back. A per-tool version re-stales on every tool
# release, so the catalog tracks tools by repo and homepage instead (CLAUDE.md).
FORBIDDEN_FIELDS: dict[str, str] = {
    "version": "the registry tracks tools by repo and homepage, not by version",
}
# deprecation: {"sunset": "YYYY-MM-DD", "replacement": "<slug>"} (#361).
# Required while a tool is deprecated, kept when it is archived, and not
# allowed on any other status. replacement is optional (lifecycle.md: "the
# replacement (if any)") and names another registry entry by slug.
DEPRECATION_FIELDS: dict[str, type] = {"sunset": str, "replacement": str}
DEPRECATION_STATUSES = ("deprecated", "archived")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_TYPES = {"cursor-plugin", "mcp-server"}
# Lifecycle statuses, in lifecycle order (standards/lifecycle.md). Every
# status set used anywhere is derived here (#171).
STATUSES = ("experimental", "beta", "active", "maintenance", "deprecated", "archived")
VALID_STATUS = frozenset(STATUSES)
# Shown on the catalog site and counted in every aggregate (hero stats,
# README, CLAUDE.md, the GitHub About line, the fleet About report).
COUNTED_STATUSES = VALID_STATUS - {"archived"}
# Still maintained in some form: checked by the fleet drift run (--all).
FLEET_LIVE_STATUSES = VALID_STATUS - {"deprecated", "archived"}
# Allowed status changes between two versions of the registry, the table in
# standards/lifecycle.md "Transitions". Keeping a status is always allowed;
# archived is final. CI enforces this on pull requests (--base, #320).
TRANSITIONS: dict[str, frozenset[str]] = {
    "experimental": frozenset({"beta"}),
    "beta": frozenset({"active"}),
    "active": frozenset({"maintenance", "deprecated"}),
    "maintenance": frozenset({"deprecated"}),
    "deprecated": frozenset({"archived"}),
    "archived": frozenset(),
}
LIFECYCLE_OVERRIDE_TOKEN = "[lifecycle-override]"
VALID_PAGES = {"static", "mkdocs", "none"}
VALID_ARCHETYPES = {"deployed-service"}
VALID_LICENSES = {"CC-BY-NC-ND-4.0", "CC-BY-NC-ND-4.0 AND MIT", "MIT", "Apache-2.0"}
NPM_SCOPE = "@tmhs/"
# Catalog filter categories, in display order. The catalog site renders one
# filter chip per category in use (scripts/sync_from_registry.py).
CATEGORIES: dict[str, str] = {
    "game-dev": "Game Dev",
    "3d-media": "3D & Media",
    "infrastructure": "Infrastructure",
    "ai": "Local AI",
    "mobile": "Mobile",
    "fintech": "Fintech",
    "productivity": "Productivity",
    "developer-tooling": "Developer Tooling",
}
DEFAULT_CATEGORY = "developer-tooling"
COUNT_FIELDS = ("skills", "rules", "mcpTools")


SCHEMA_URL = "https://tmhsdigital.github.io/Developer-Tools-Directory/registry.schema.json"
_JSON_TYPES = {str: "string", int: "integer", bool: "boolean", dict: "object", list: "array"}


def json_schema() -> dict[str, Any]:
    """registry.json as a JSON Schema (draft 2020-12), built from the
    constants above so it cannot drift from :func:`validate` (#182).
    sync_from_registry writes it to registry.schema.json and its --check
    fails when the file is stale.

    The schema covers what a schema can say: fields, types, enums, the npm
    scope, https homepages, and the conditional rules. Cross-entry checks
    (unique slug and repo) remain the validator's alone, and the validator
    stays the authority."""
    props: dict[str, Any] = {}
    for field, kind in {**SCHEMA, **OPTIONAL}.items():
        props[field] = {"type": _JSON_TYPES[kind]}
    for field in COUNT_FIELDS:
        props[field]["minimum"] = 0
    props["type"]["enum"] = sorted(VALID_TYPES)
    props["status"]["enum"] = list(STATUSES)
    props["pagesType"]["enum"] = sorted(VALID_PAGES)
    props["license"]["enum"] = sorted(VALID_LICENSES)
    props["category"]["enum"] = list(CATEGORIES)
    props["archetype"]["enum"] = sorted(VALID_ARCHETYPES)
    props["topics"]["items"] = {"type": "string"}
    props["repo"]["pattern"] = "^[^/]+/[^/]+$"
    props["homepage"]["pattern"] = "^(https://.*)?$"
    # At least one character after the scope: "@tmhs/" alone names no package (#276).
    props["npm"]["pattern"] = "^" + NPM_SCOPE + "."
    props["category"]["description"] = "Catalog filter chip; defaults to %s." % DEFAULT_CATEGORY
    props["status"]["description"] = "Lifecycle status (standards/lifecycle.md)."
    props["deprecation"] = {
        "type": "object",
        "description": (
            "Sunset date and replacement slug; required while status is "
            "deprecated (standards/lifecycle.md)."
        ),
        "required": ["sunset"],
        "properties": {
            "sunset": {"type": "string", "pattern": _DATE.pattern},
            "replacement": {"type": "string", "minLength": 1},
        },
        "additionalProperties": False,
    }

    def when(cond: dict[str, Any], then: dict[str, Any]) -> dict[str, Any]:
        return {"if": cond, "then": then}

    rules = [
        when(
            {"properties": {"pagesType": {"enum": ["static", "mkdocs"]}}, "required": ["pagesType"]},
            {"properties": {"homepage": {"minLength": 1}}},
        ),
        when({"required": ["archetype"]}, {"properties": {"type": {"const": "mcp-server"}}}),
        when(
            {"properties": {"archetype": {"const": "deployed-service"}}, "required": ["archetype"]},
            {"not": {"required": ["npm"]}},
        ),
        when(
            {
                "properties": {
                    "type": {"const": "mcp-server"},
                    "status": {"not": {"const": "experimental"}},
                },
                "required": ["type", "status"],
                "not": {"required": ["archetype"]},
            },
            {"required": ["npm"], "properties": {"npm": {"minLength": len(NPM_SCOPE) + 1}}},
        ),
        when(
            {"properties": {"status": {"const": "deprecated"}}, "required": ["status"]},
            {"required": ["deprecation"]},
        ),
        when(
            {"required": ["deprecation"]},
            {"properties": {"status": {"enum": list(DEPRECATION_STATUSES)}}},
        ),
    ]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URL,
        "title": "TMHSDigital Developer Tools registry",
        "description": (
            "Generated from scripts/validate_registry.py by "
            "scripts/sync_from_registry.py; do not edit by hand."
        ),
        "type": "array",
        "items": {
            "type": "object",
            "required": list(SCHEMA),
            "properties": props,
            # Unknown keys are typos or retired fields (#349).
            "additionalProperties": False,
            "allOf": rules,
        },
    }


def validate(data: Any) -> list[str]:
    """Return a list of human-readable errors (empty when valid)."""
    if not isinstance(data, list):
        return ["registry.json must be an array"]

    errors: list[str] = []
    seen_slugs: dict[str, str] = {}
    seen_repos: dict[str, str] = {}

    for i, tool in enumerate(data):
        label = "Entry %d (%s)" % (i, tool.get("name", "?") if isinstance(tool, dict) else "?")
        if not isinstance(tool, dict):
            errors.append("%s: must be an object" % label)
            continue

        for field, expected in SCHEMA.items():
            if field not in tool:
                errors.append("%s: missing required field '%s'" % (label, field))
            elif not isinstance(tool[field], expected) or (
                expected is int and isinstance(tool[field], bool)
            ):
                errors.append(
                    "%s: '%s' must be %s, got %s"
                    % (label, field, expected.__name__, type(tool[field]).__name__)
                )
        for field, expected in OPTIONAL.items():
            if field in tool and not isinstance(tool[field], expected):
                errors.append("%s: optional '%s' must be %s" % (label, field, expected.__name__))
        for field in tool:
            if field in FORBIDDEN_FIELDS:
                errors.append("%s: field '%s' is not allowed (%s)" % (label, field, FORBIDDEN_FIELDS[field]))
            elif field not in SCHEMA and field not in OPTIONAL:
                errors.append("%s: unknown field '%s'" % (label, field))
        errors.extend(_deprecation_errors(label, tool))

        for field in COUNT_FIELDS:
            value = tool.get(field)
            if isinstance(value, int) and not isinstance(value, bool) and value < 0:
                errors.append("%s: '%s' must be >= 0" % (label, field))

        if tool.get("type") not in VALID_TYPES:
            errors.append("%s: type must be one of %s" % (label, sorted(VALID_TYPES)))
        if tool.get("status") not in VALID_STATUS:
            errors.append("%s: status must be one of %s" % (label, sorted(VALID_STATUS)))
        if tool.get("pagesType") not in VALID_PAGES:
            errors.append("%s: pagesType must be one of %s" % (label, sorted(VALID_PAGES)))
        if tool.get("license") not in VALID_LICENSES:
            errors.append("%s: license must be one of %s" % (label, sorted(VALID_LICENSES)))

        if "category" in tool and tool["category"] not in CATEGORIES:
            errors.append("%s: category must be one of %s" % (label, list(CATEGORIES)))

        topics = tool.get("topics", [])
        if isinstance(topics, list) and not all(isinstance(t, str) for t in topics):
            errors.append("%s: topics must be array of strings" % label)

        slug = tool.get("slug")
        if isinstance(slug, str):
            if slug in seen_slugs:
                errors.append("%s: duplicate slug '%s' (also %s)" % (label, slug, seen_slugs[slug]))
            seen_slugs[slug] = label
        repo = tool.get("repo")
        if isinstance(repo, str):
            key = repo.lower()
            if key in seen_repos:
                errors.append("%s: duplicate repo '%s' (also %s)" % (label, repo, seen_repos[key]))
            seen_repos[key] = label
            if repo.count("/") != 1:
                errors.append("%s: repo must be 'owner/name'" % label)

        homepage = tool.get("homepage")
        if tool.get("pagesType") in ("static", "mkdocs") and not homepage:
            errors.append("%s: homepage is required when pagesType is not 'none'" % label)
        if homepage and not str(homepage).startswith("https://"):
            errors.append("%s: homepage must be an https URL" % label)

        npm = tool.get("npm")
        if "npm" in tool and isinstance(npm, str) and not npm.startswith(NPM_SCOPE):
            errors.append("%s: npm package must use the %s scope" % (label, NPM_SCOPE))
        elif npm == NPM_SCOPE:
            errors.append("%s: npm must name a package after the %s scope" % (label, NPM_SCOPE))

        archetype = tool.get("archetype")
        if "archetype" in tool:
            if archetype not in VALID_ARCHETYPES:
                errors.append("%s: archetype must be one of %s" % (label, sorted(VALID_ARCHETYPES)))
            if tool.get("type") != "mcp-server":
                errors.append("%s: archetype is only valid for mcp-server entries" % label)
        if tool.get("type") == "mcp-server":
            if archetype == "deployed-service":
                if "npm" in tool:
                    errors.append("%s: deployed-service must omit npm" % label)
            elif not (isinstance(npm, str) and npm.strip()):
                # An experimental server may not be published yet; every
                # other npm-archetype server must name its package.
                if tool.get("status") != "experimental":
                    errors.append("%s: mcp-server entries must have a non-empty npm field" % label)

    slugs = {t.get("slug") for t in data if isinstance(t, dict)}
    for i, tool in enumerate(data):
        if not isinstance(tool, dict):
            continue
        dep = tool.get("deprecation")
        if isinstance(dep, dict) and isinstance(dep.get("replacement"), str):
            replacement = dep["replacement"]
            label = "Entry %d (%s)" % (i, tool.get("name", "?"))
            if replacement == tool.get("slug"):
                errors.append("%s: deprecation.replacement cannot name itself" % label)
            elif replacement and replacement not in slugs:
                errors.append(
                    "%s: deprecation.replacement '%s' is not a registry slug" % (label, replacement)
                )

    return errors


def _deprecation_errors(label: str, tool: dict[str, Any]) -> list[str]:
    """The deprecation object's own rules (#361); the replacement slug is
    checked against the whole registry in :func:`validate`."""
    status = tool.get("status")
    if "deprecation" not in tool:
        if status == "deprecated":
            return ["%s: a deprecated entry needs deprecation.sunset (standards/lifecycle.md)" % label]
        return []
    if status not in DEPRECATION_STATUSES:
        return [
            "%s: deprecation is only valid when status is %s"
            % (label, " or ".join(DEPRECATION_STATUSES))
        ]
    dep = tool["deprecation"]
    if not isinstance(dep, dict):
        return []  # the type error is reported with the other optional fields
    errors = []
    for key in dep:
        if key not in DEPRECATION_FIELDS:
            errors.append("%s: unknown field 'deprecation.%s'" % (label, key))
    sunset = dep.get("sunset")
    if sunset is None:
        errors.append("%s: deprecation.sunset is required" % label)
    elif not isinstance(sunset, str) or not _DATE.match(sunset) or not _is_date(sunset):
        errors.append("%s: deprecation.sunset must be a YYYY-MM-DD date" % label)
    replacement = dep.get("replacement")
    if "replacement" in dep and not (isinstance(replacement, str) and replacement):
        errors.append("%s: deprecation.replacement must be a non-empty slug" % label)
    return errors


def _is_date(value: str) -> bool:
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def lifecycle_errors(base: Any, head: Any) -> list[str]:
    """Status changes and removals between *base* and *head* that
    standards/lifecycle.md does not allow (#320). Entries are matched by
    slug, then by repo, so renaming one of the two is not a removal. New
    entries are not checked here."""
    if not isinstance(base, list) or not isinstance(head, list):
        return []
    by_slug: dict[str, dict[str, Any]] = {}
    by_repo: dict[str, dict[str, Any]] = {}
    for tool in head:
        if isinstance(tool, dict):
            if isinstance(tool.get("slug"), str):
                by_slug[tool["slug"]] = tool
            if isinstance(tool.get("repo"), str):
                by_repo[tool["repo"].lower()] = tool
    errors = []
    for old in base:
        if not isinstance(old, dict):
            continue
        name = old.get("name", "?")
        new = by_slug.get(old.get("slug")) or by_repo.get(str(old.get("repo", "")).lower())
        if new is None:
            errors.append(
                "%s: removed from the registry; entries stay for the record, "
                "set status to deprecated or archived instead (standards/lifecycle.md)" % name
            )
            continue
        before, after = old.get("status"), new.get("status")
        if before == after or before not in TRANSITIONS or after not in VALID_STATUS:
            continue
        if after not in TRANSITIONS[before]:
            allowed = ", ".join(sorted(TRANSITIONS[before])) or "none (archived is final)"
            errors.append(
                "%s: status %s -> %s is not an allowed lifecycle transition "
                "(allowed from %s: %s; standards/lifecycle.md)" % (name, before, after, before, allowed)
            )
    return errors


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: "list[str] | None" = None) -> int:
    """CLI entry point. *argv* includes the program name, like sys.argv."""
    parser = argparse.ArgumentParser(
        prog="validate_registry.py",
        description="Validate registry.json against the registry contract.",
    )
    parser.add_argument(
        "path", nargs="?", type=Path, default=REPO_ROOT / "registry.json",
        help="registry file to validate (default: registry.json at the repo root)",
    )
    parser.add_argument(
        "--base", type=Path, metavar="FILE",
        help="an earlier registry.json (the pull request base); reject removed "
        "entries and status changes standards/lifecycle.md does not allow",
    )
    parser.add_argument(
        "--allow-lifecycle-override", action="store_true",
        help="report lifecycle violations from --base as warnings instead of "
        "errors (CI sets this when the PR title or body contains %s)" % LIFECYCLE_OVERRIDE_TOKEN,
    )
    args = parser.parse_args((sys.argv if argv is None else argv)[1:])
    path = args.path
    try:
        data = _read(path)
    except (OSError, ValueError) as exc:
        print("::error::cannot read %s: %s" % (path, exc), file=sys.stderr)
        return 1
    errors = validate(data)
    if args.base is not None:
        try:
            base = _read(args.base)
        except (OSError, ValueError) as exc:
            print("::error::cannot read base registry %s: %s" % (args.base, exc), file=sys.stderr)
            return 1
        lifecycle = lifecycle_errors(base, data)
        if args.allow_lifecycle_override:
            for e in lifecycle:
                print("::warning::%s (allowed by %s)" % (e, LIFECYCLE_OVERRIDE_TOKEN), file=sys.stderr)
        else:
            errors.extend(lifecycle)
    if errors:
        for e in errors:
            print("::error::" + e, file=sys.stderr)
        return 1
    print("Registry valid: %d tools" % len(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
