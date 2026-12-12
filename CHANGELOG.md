# Changelog

Notable changes to the Developer Tools Directory meta-repo. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the `VERSION` file ([standards/versioning.md](standards/versioning.md)). Releases up to v1.20.0 are described only in [GitHub Releases](https://github.com/TMHSDigital/Developer-Tools-Directory/releases).

## [Unreleased]

### Security

- `v*` tags are protected by a repository ruleset ("release tags"): creating, moving or deleting one is blocked except for deploy keys. `release.yml` pushes tags over SSH with the `RELEASE_TAG_KEY` write deploy key, which no other workflow references (#281).

### Fixed

- Meta `release.yml` resumes a release whose tag was pushed but whose GitHub Release was never created (a run that failed part-way), instead of treating it as released and no-oping on every later run (#287).
- Meta `release.yml` fails, listing the commits, when a `feat:` or `fix:` lands under an already-released `VERSION` (two PRs made the same bump), instead of shipping it in no release (#282).
- Scaffolded tool-repo `release.yml` (cursor-plugin, mcp-server and deployed-service) does the same: when the tag for the current version exists, a `feat:` or `fix:` without `[skip version]` after it fails the run (#282). Existing tool repos pick this up only when their workflows are re-aligned with the template.
