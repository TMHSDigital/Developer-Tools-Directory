# `DRIFT_CHECK_TOKEN` setup

The drift checker's `--all` / `--remote` mode sparse-checks every live
tool repo from the registry (every status except `deprecated` and
`archived`). If the token is scoped to selected repositories, add each new
registry entry to its repository list. This requires cross-repo read access that
the workflow's auto-issued `GITHUB_TOKEN` does not have. `DRIFT_CHECK_TOKEN`
is the dedicated fine-grained PAT that fills that gap.

## What it does

| Mode    | Token used                  | What it can do                        |
| ------- | --------------------------- | ------------------------------------- |
| `self`  | `GITHUB_TOKEN` (default)    | check the calling repo's checkout     |
| `all`   | `DRIFT_CHECK_TOKEN`         | sparse-checkout every registry entry  |
| sticky  | `GITHUB_TOKEN` (`issues-token`) | open / edit / close the drift issue on the meta-repo |

The composite action accepts the token as the `github-token` input. The
meta-repo workflow falls back to `GITHUB_TOKEN` if `DRIFT_CHECK_TOKEN` is
unset:

```yaml
github-token: ${{ secrets.DRIFT_CHECK_TOKEN || secrets.GITHUB_TOKEN }}
```

## Required scopes

Create a **fine-grained** PAT (not classic) at
<https://github.com/settings/personal-access-tokens>.

**Resource owner:** `TMHSDigital`

**Repository access:** the meta-repo plus every live registry repo. `--all`
checks every entry whose status is not `deprecated` or `archived` (17 repos
at the time of writing). Print the current list instead of copying it from
here, since it grows with the registry:

```bash
python -c "import json; print('TMHSDigital/Developer-Tools-Directory'); [print(t['repo']) for t in json.load(open('registry.json')) if t['status'] not in ('deprecated', 'archived')]"
```

If the token is scoped to selected repositories, add each new registry
entry to it when the tool is registered.

**Repository permissions:**

| Permission | Level | Why                                                       |
| ---------- | ----- | --------------------------------------------------------- |
| Contents   | Read  | sparse-checkout `AGENTS.md`, `CLAUDE.md`, `skills/`, `rules/` |
| Metadata   | Read  | mandatory for any fine-grained PAT                        |

The drift checker does NOT need `Issues: Write` on `DRIFT_CHECK_TOKEN`.
Sticky-issue upsert uses the workflow's auto-issued `GITHUB_TOKEN` (with
`issues: write` granted in the workflow's `permissions:` block) instead,
because fine-grained PATs can have inconsistent GraphQL access - the
`updateIssue` mutation has been observed to fail with "Resource not
accessible" even when the REST `createIssue` succeeds. Two-token model:

- `DRIFT_CHECK_TOKEN` → cross-repo `Contents: Read`
- `GITHUB_TOKEN` → same-repo `Issues: Write`

**Expiration:** 90 days is recommended. Calendar a rotation.

## Add it as a repo secret

```pwsh
gh secret set DRIFT_CHECK_TOKEN `
  --repo TMHSDigital/Developer-Tools-Directory `
  --body "<paste-pat>"
```

Or via the web UI: <https://github.com/TMHSDigital/Developer-Tools-Directory/settings/secrets/actions/new>

## Verify

```pwsh
gh secret list --repo TMHSDigital/Developer-Tools-Directory
```

Should list `DRIFT_CHECK_TOKEN`. Trigger a smoke run:

```pwsh
gh workflow run drift-check.yml `
  --repo TMHSDigital/Developer-Tools-Directory
gh run watch
```

The run writes a step summary in every case. When drift is found the
checker exits 1 and the job fails by design (the action's "Propagate
checker exit code" step), so a red run with findings in the summary means
the token works and there is drift to fix. A run where every repo shows
`remote snapshot failed ... could not read Username` means the token is
the problem.

## Fallback behavior

If `DRIFT_CHECK_TOKEN` is unset, the workflow falls back to
`GITHUB_TOKEN`. The implications:

| Operation          | Without `DRIFT_CHECK_TOKEN`   |
| ------------------ | ----------------------------- |
| `mode=self`        | works (meta-repo only)        |
| `mode=all`         | works for public repos; fails for private ones |
| sticky issue       | works (issues on meta-repo)   |

Any valid token can clone a public repo, so while every registry repo is
public the `GITHUB_TOKEN` fallback is enough for `mode=all`; the PAT is
only required once a private repo joins the registry.

An **expired or revoked** `DRIFT_CHECK_TOKEN` still takes precedence over
the fallback. The checker then retries each public repo without
credentials and logs `warning: the token was rejected for <repo>` once per
repo, so the report keeps working, but private repos would fail. Rotate the
token when you see that warning, or delete the secret to use the fallback.
With no token at all, `--remote`/`--all` clone without credentials.

Tool-repo workflows that consume the composite action via `mode=self`
do NOT need `DRIFT_CHECK_TOKEN`; their own `GITHUB_TOKEN` is enough.

## Rotation

When the PAT nears expiration:

1. Create the new token with the same scopes.
2. `gh secret set DRIFT_CHECK_TOKEN --body "<new>"` - overwrites in place.
3. Trigger one `workflow_dispatch` run to confirm.
4. Revoke the old token at
   <https://github.com/settings/personal-access-tokens>.

If the old token is revoked before the new one is uploaded, the next
scheduled run reports every repo as a failed snapshot and exits 2 without
touching the sticky issue.
