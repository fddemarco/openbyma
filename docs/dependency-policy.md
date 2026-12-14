# Dependency policy: a 7-day cooldown

Most supply-chain attacks on package registries (a hijacked maintainer account, a malicious release, a moved Git tag)
are found and pulled within days. OpenBYMA waits 7 days before it takes any new release, so most of these never reach
it. Everything it runs is also pinned exactly, so nothing changes between two builds unless a commit says so.

## Where the rule lives

| What | Pinned by | The 7 days |
|---|---|---|
| npm packages (`frontend/`) | `pnpm-lock.yaml` (versions and integrity hashes) | `minimumReleaseAge: 10080` (minutes) in `frontend/pnpm-workspace.yaml`: pnpm won't resolve a younger release |
| pnpm itself | `packageManager` in `frontend/package.json` (version and sha512); CI and the image both use it | Dependabot npm cooldown |
| Python packages (`backend/`) | `uv.lock` (versions and hashes) | `exclude-newer = "7 days"` in `backend/pyproject.toml`: uv won't resolve a younger release (rolling, recorded in `uv.lock`) |
| uv itself | `ghcr.io/astral-sh/uv:<version>@sha256:...` in `deploy/Dockerfile`, the same `version` in every `setup-uv` step | updated by hand, to a release at least 7 days old |
| Docker base images | `deploy/Dockerfile`: `<tag>@sha256:<digest>` | Dependabot docker cooldown |
| GitHub Actions | every `uses:` is a full commit SHA, the tag in a comment | Dependabot github-actions cooldown |
| Terraform providers | `infra/gcp/.terraform.lock.hcl` (hashes) | Dependabot terraform cooldown |

`.github/dependabot.yml` opens weekly, grouped version-update PRs for npm, uv, Docker, Actions and Terraform, each with
`cooldown: default-days: 7`.

## Security fixes don't wait

Dependabot **security** updates (the ones that close an alert) skip the cooldown and open as soon as an advisory is
published. Turn them on in Settings -> Code security -> Dependabot security updates.

The catch is that a fix younger than 7 days is refused by pnpm and uv themselves, so that Dependabot PR (or your own
`uv lock` / `pnpm install`) fails to resolve until the fix is a week old. When a fix can't wait, exempt that one
package, with a comment that says why and until when, in the same PR:

- uv, in `backend/pyproject.toml`:
  ```toml
  exclude-newer-package = { trackio = false } # why; drop after <date>
  ```
  then `cd backend && uv lock --upgrade-package <name>`.
- pnpm, in `frontend/pnpm-workspace.yaml`:
  ```yaml
  minimumReleaseAgeExclude:
    - <name> # why; drop after <date>
  ```
  then `cd frontend && pnpm update <name>` (add `--depth Infinity` for a transitive dependency).
- An image or an action: pin the new digest or SHA by hand in the PR.

Remove the exemption once the release is a week old; leaving it in turns the cooldown off for that package for good.

Current exemptions: `trackio` (0.47.0, released 2026-12-10, is what allows the Pillow 13 security fix). Drop it after
2026-12-17.

## What it doesn't cover

- A malicious release that stays unnoticed for more than 7 days. The cooldown narrows the window; it doesn't close it.
- Dependencies of the tools themselves that are fetched at run time and not pinned here, such as Checkov's pip install
  in `infra-check.yml` (pinned to a version, not a hash) and the Playwright browser.
- Anything installed by hand on a developer laptop outside `make install`.
