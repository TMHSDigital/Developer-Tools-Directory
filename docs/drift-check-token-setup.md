# Drift check tokens

The drift checker's `--all` / `--remote` mode sparse-checks every live
tool repo from the registry (every status except `deprecated` and
`archived`). The meta-repo's `drift-check.yml` workflow does this with the
workflow's built-in `GITHUB_TOKEN`. There is no personal access token and
no secret to configure.

## Why the built-in token is enough

Every registry repo is public, and any valid token can clone a public
repo. If GitHub refuses the token for a repo anyway, the checker retries
that repo without credentials and logs
`warning: the token was rejected for <repo>`, so the report keeps working.

| Operation      | Token                                  | Permission in `drift-check.yml` |
| -------------- | -------------------------------------- | ------------------------------- |
| `mode=all`     | `GITHUB_TOKEN` (`github-token` input)  | `contents: read`                |
| sticky issue   | `GITHUB_TOKEN` (`issues-token` input)  | `issues: write`                 |
| `mode=self`    | the caller's own `GITHUB_TOKEN`        | `contents: read`                |

Tool-repo workflows that consume the composite action via `mode=self`
need nothing beyond their own `GITHUB_TOKEN`.

The checker only updates a report issue opened by GitHub Actions or by the
repository owner. If the report is opened with another account's token, list
that account in `DRIFT_CHECK_STICKY_AUTHORS` (comma separated).

## If a private repo joins the registry

`GITHUB_TOKEN` cannot read another private repo. Do not add a personal
access token back. Instead, install a GitHub App on the organization with
`Contents: Read` on the private repo, mint an installation token in the
workflow (`actions/create-github-app-token`), and pass it as the
`github-token` input. Keep `issues-token` on `GITHUB_TOKEN`.

## Verify

```pwsh
gh workflow run drift-check.yml --repo TMHSDigital/Developer-Tools-Directory
gh run watch
```

When drift is found the checker exits 1 and the job fails by design (the
action's "Propagate checker exit code" step), so a red run with findings in
the step summary means the clones worked and there is drift to fix. When
the clones are the problem, look in the job log rather than the summary:
if every clone fails, the `remote snapshot failed` errors appear only in
the job log.
