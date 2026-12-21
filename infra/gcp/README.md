# infra/gcp: OpenBYMA on Google Cloud

Terraform for the whole app on Google Cloud, applied by `.github/workflows/infra.yml` (dry run on a manual run; build,
push and apply on a published release). `bootstrap.sh` is the one-time setup run in Cloud Shell. Nothing runs on your
computer and there are no keys or secrets in GitHub: it signs in to Google with short-lived OIDC tokens.

```
users  --HTTPS + Google sign-in (IAP)--> Cloud Run "openbyma" (user app) ---------+
admins --HTTPS + Google sign-in (IAP)--> Cloud Run "openbyma-admin" (admin app) --+--TLS--> Neon Postgres (app database)
Cloud Scheduler (Sat 09:00 ART) --> Cloud Run job "openbyma-weekly" --------------+
gs://<project>-openbyma-data (warehouse snapshot): the admin app and the job read and write it, the user app reads it
```

| File | What |
|---|---|
| `main.tf` | APIs, the database URL secret (read, not managed), the snapshot bucket, the image registry |
| `app.tf` | Grants to the app's service accounts (made by `bootstrap.sh`), the two Cloud Run services behind IAP, the weekly job and its schedule |
| `budget.tf` | Monthly budget alert on the billing account |
| `bootstrap.sh` | One time, in Cloud Shell: state bucket, secrets, deployer and app service accounts, GitHub trust |
| `harden-project.sh` | Optional, in Cloud Shell: removes the default network and default compute account if the project has them |
| `teardown.sh` | When you're done, in Cloud Shell: removes what `bootstrap.sh` made and the snapshot bucket (see Turning it off) |
| `iap-oauth.sh` | One time, in Cloud Shell after the first deploy: the Google sign-in client IAP uses |
| `tests/` | Offline plan tests with mocked providers: `make infra-check` (or `terraform init -backend=false && terraform test`) |

The image is built from `deploy/Dockerfile`: one image for both services (uvicorn, serving the built UI too: the user
app by default, the admin app with `app.admin_api.main:app` and `dist/admin`) and the job (`deploy/weekly.sh`, the same
steps the GitHub weekly workflow ran).

## How it works

- **Two apps, kept apart:** `openbyma` (the user app: each person's holdings, trades, alerts, strategies, summary,
  Settings) and `openbyma-admin` (loads, dbt, Data sync, Recover, the CEDEAR mapping). They run different code (the
  user app has no load, dbt or sync routes and the admin app none that read users' data), as different service
  accounts, behind different IAP allow-lists (`USER_ACCESS`, `ADMIN_ACCESS`). Being let into the admin app by IAP (the
  `roles/iap.httpsResourceAccessor` binding on that service) is what makes someone an admin; there is no second list
  in the app. Each app verifies IAP's signed header against its own audience, so a token for one is refused by the
  other. The user app may only read the snapshot bucket and can't start the job.
- **Admin app:** Cloud Run service `openbyma-admin`, at most one instance (DuckDB has one writer, and the warehouse lives in the
  instance's in-memory disk). It scales to zero; on start it restores the warehouse from the snapshot bucket, so the
  first page after a pause waits for that. dbt and the Data sync buttons work as locally. Loads don't run in it: see
  the next point.
- **Loads (Run, Recover, Run now):** each one is an execution of the Cloud Run job `openbyma-run`, which restores the
  snapshot, runs that one load (or the daily chain) and pushes the snapshot back; press **Pull** in the admin app to
  see the result in its Data pages. Google stops an execution after `run_timeout_minutes` (Terraform variable, 30 by
  default; `RUN_TIMEOUT_MINUTES` tells the app the same), and the app then marks the run failed with that duration.
  Only one load at a time: the admin app refuses to start one while a run is unfinished in the app database or an
  execution of `openbyma-run` or `openbyma-weekly` is still running (it may list both jobs' executions). Each run on
  the Runs page links to its execution's logs. Before this job, loads ran inside the admin service, which Cloud Run
  could stop when it scaled down, leaving runs "running".
- **User app:** Cloud Run service `openbyma`, at most one instance. On start it restores its own copy of the warehouse
  from the snapshot, so new data reaches it when a new instance starts (after it scales to zero, or a deploy). It
  creates a user on each account's first visit. Data saved before the app had users stays hidden until you give it to
  your account once (step 8).
- **Sign-in:** IAP on each service. Only the accounts in its list get through; everyone else is turned away by Google
  before the app starts.
- **Weekly load:** Cloud Scheduler starts the `openbyma-weekly` job on Saturdays at 09:00 Buenos Aires time. It
  restores the snapshot, loads BYMA and Yahoo, syncs the CEDEAR mapping, runs dbt and the indicators, and pushes the
  snapshot back. The admin app's **Recover** button starts the same job with `SOURCES` / `RECOVER_FROM` / `RECOVER_TO`
  overrides. Runs are recorded in Neon with trigger `github` (the weekly job), so they show on the Runs page, here and
  in a local app pointed at the same `DATABASE_URL`. On regular (not recovery) runs it then checks everyone's alerts and
  sends each user their weekly summary when `GMAIL_USER` is set, to where each user asked on Settings. The Gmail app
  password comes from the Secret Manager secret `openbyma-gmail-app-password` and the Telegram bot token from
  `openbyma-telegram-bot-token` (both made by `bootstrap.sh` from hidden prompts; only the user app and the job may read
  them). Links point at the user app (`APP_URL`).
  Once `GCP_PROJECT_ID` is set, the GitHub `weekly.yml` workflow stops running.
- **App database:** stays on Neon (free tier), reached over TLS. Its connection string lives in the Secret Manager
  secret `openbyma-database-url`, which `bootstrap.sh` creates and fills from a hidden prompt, so the value never passes
  through Terraform, its state, a plan or GitHub. Only the two apps and the job may read it. To change it:
  `printf '%s' "<new url>" | gcloud secrets versions add openbyma-database-url --data-file=-`, then redeploy (or wait for
  the next instance: both read the `latest` version at start).
- **Snapshot bucket:** private (public access prevention enforced), uniform access, versioned: each push keeps the
  previous four snapshots as noncurrent versions.
- **Identities:** the app, the job and the scheduler each have their own service account with only what they use
  (bucket objects and the secret for the first two; the app may start the job with overrides; the scheduler may only
  start it). The deployer may "act as" these three accounts and no others, and manages who reads the
  secrets through a custom role that cannot read their values.
- **GitHub -> Google:** as in just-transit, Workload Identity Federation trusts only tokens from this repository (by
  numeric id) and owner, from `infra.yml`, started by your account, from a release on a `v*` tag or a manual run on
  `main`, on a protected ref. The `terraform-deployer` account has a fixed list of roles (no Owner or Editor). The state
  lives in a private, versioned bucket.
- **Budget alert:** emails you at 50%, 90% and 100% of `budget_amount_usd` (US$10 by default).

**Cost.** Close to zero for one user: Cloud Run (services, the weekly job and the run job), Scheduler (3 free jobs), Secret Manager (6 free
secret versions), the registry (0.5 GB free) and a small bucket stay within or near their free tiers. Neon stays on its
free plan. No database instance, no VMs, no VPC and no Cloud NAT. The app's instance keeps its CPU while it is up
(`cpu_idle = false`), which counts against Cloud Run's free vCPU-seconds only while you use the app.

## First-time setup

1. **Project.** In the [Google Cloud console](https://console.cloud.google.com/projectcreate), create a project, e.g.
   `openbyma`, linked to your billing account. Note its **project ID**.
2. **Protect `main`, the release tags and deploys.** Settings -> Rules -> Rulesets: a branch ruleset for `main` (restrict
   deletions, block force pushes), and a tag ruleset for `v*` that restricts creations, updates and deletions, with
   Repository admin in the bypass list. Then Settings -> Environments -> New environment `gcp`, with yourself as a
   required reviewer: you approve each deploy there. Google only accepts tokens from protected refs, and the bootstrap
   checks the rulesets and the environment (through GitHub's public API) before it changes anything.
3. **Bootstrap.** In [Cloud Shell](https://shell.cloud.google.com/?show=terminal):
   ```sh
   git clone https://github.com/<owner>/<repo>
   PROJECT_ID=<project-id> REGION=us-east1 GITHUB_REPO=<owner>/<repo> GITHUB_ACTOR=<your-github-login> \
     <repo>/infra/gcp/bootstrap.sh
   ```
   It looks up the numeric ids Google will trust (the repository's, its owner's and your account's) on GitHub's public
   API, shows them and asks you to confirm. Then it checks the rulesets and the `gcp` environment, asks once for the Neon connection string (the
   one in your `.env` / `NEON_DATABASE_URL`), the Gmail app password and the Telegram bot token (empty skips either;
   none is echoed), then creates the state bucket, the secrets, the deployer account, the app's service accounts and
   the GitHub trust, and prints the repository variables. Add `--dry-run` to run every check and print what it would
   change, without changing anything or asking for secrets; do that first whenever you re-run a newer version.
   Optional, if the Compute API was ever on in this project: `PROJECT_ID=<project-id>
   <repo>/infra/gcp/harden-project.sh` removes the default network (open SSH/RDP rules) and disables the default
   compute account, asking before each (`--dry-run` too). A new project that never enabled Compute has neither.
4. **GitHub variables.** Settings -> Secrets and variables -> Actions -> **Variables**: add what the script printed
   (`GCP_PROJECT_ID`, `GCP_BILLING_ACCOUNT`, `GCP_WIF_PROVIDER`, `GCP_DEPLOYER_SA`, `TF_STATE_BUCKET`, `GCP_REGION`,
   `USER_ACCESS`, `ADMIN_ACCESS` (each a comma-separated list of Google accounts, `group:<group email>` or
   `domain:<domain>`; a Google Group lets you add and remove people without a deploy), and for email `GMAIL_USER`, for Telegram `TELEGRAM_TOKEN_SECRET`). None is a secret.
5. **Dry run.** Actions -> **infra** -> Run workflow. The summary shows the plan.
6. **Deploy.** Publish a release on a new `v*` tag. The run builds and pushes the image and applies in a few minutes;
   the summary shows the app's URL. If the first apply fails on a permission that was
   just granted, re-run the job: IAM changes take a minute to spread.
7. **Sign-in client (once).** In Cloud Shell: `PROJECT_ID=<project-id> REGION=us-east1 openbyma/infra/gcp/iap-oauth.sh`,
   and follow it (an External consent screen, either in Testing with each person as a test user or published, which group and
   domain entries need; and a Web application OAuth client).
8. **Move the data over (once).**
   - Snapshot, from your laptop with the old `.env` (`HF_DATASET`, `HF_TOKEN`) and `gcloud auth application-default login`:
     `make pull-data`, then `GCS_BUCKET=<project-id>-openbyma-data make push-data` (GCS wins over Hugging Face when
     both are set).
   - App database: nothing to move. Pipelines, runs and the manual CEDEAR mappings stay in Neon. Give the holdings,
     alerts and strategies saved before the app had users to your account, from your laptop:
     `cd backend && DATABASE_URL=<the Neon URL> uv run python -m scripts.users claim you@gmail.com`.
   - Then retire the old setup: the `NEON_DATABASE_URL`, `HF_TOKEN`, `GMAIL_USER` and `GMAIL_APP_PASSWORD` secrets
     and the `HF_DATASET` variable in GitHub (`GMAIL_USER` moves to a variable), and the Hugging Face dataset. Keep
     the Neon project.
9. **Check.** Open the URL and sign in; run the job once with `gcloud run jobs execute openbyma-weekly --region
   us-east1` and watch it on the Runs page.

**Updates.** Merge to `main` and publish a release. **Users:** with a Google Group in `USER_ACCESS` or `ADMIN_ACCESS`, add or
remove the person in the group; it takes effect within minutes, no deploy. Otherwise edit the variable (both lists are
authoritative), add the address as a test user if the consent screen is in Testing, and publish a release. Each
person sets their alert and summary destinations on the user app's Settings page. **Logs:** Cloud Run -> openbyma (or the job) -> Logs.

## Turning it off

Everything OpenBYMA uses, in the order to remove it. Steps 1 and 2 need the GitHub variables and the deployer, so the
GitHub clean-up comes after them. Each step says what it costs if you skip it.

1. **What Terraform made** (the apps, the weekly job and its schedule, the image registry and images, the budget, every
   grant). Actions -> **infra** -> Run workflow, from `main`, with **destroy_project** set to the project id. It waits
   for your approval in the `gcp` environment, like a deploy, and the summary lists what it destroyed. The snapshot
   bucket is left for step 2: the deployer can't read or delete its objects.
2. **What `bootstrap.sh` made, and the data.** In Cloud Shell, first with `--dry-run` to see the list:
   ```sh
   PROJECT_ID=<project-id> <repo>/infra/gcp/teardown.sh --dry-run
   PROJECT_ID=<project-id> <repo>/infra/gcp/teardown.sh
   ```
   It refuses to start while the apps still exist (step 1 first), asks you to type the project id, then deletes the
   snapshot bucket with every version, the GitHub trust (the `github` Workload Identity pool: GitHub can't sign in to
   Google from then on), the deployer and its billing-account role, the app's four service accounts, the two custom
   roles, the three secrets and, last, the Terraform state bucket.
3. **The Google Cloud project.** Console -> IAM & Admin -> Settings -> **Shut down**. This removes everything left: the
   enabled APIs, the IAP sign-in client and consent screen (`iap-oauth.sh`), the soft-deleted pool and roles, and any
   project-level grants that name deleted accounts. Google keeps the project restorable for 30 days, then deletes it.
   If you keep the project instead, delete the OAuth client under Google Auth Platform -> Clients, and unlink billing
   (Billing -> Account management) if nothing else in it should be billed.
4. **GitHub.** Settings -> Secrets and variables -> Actions:
   - Variables: delete `GCP_PROJECT_ID`, `GCP_BILLING_ACCOUNT`, `GCP_WIF_PROVIDER`, `GCP_DEPLOYER_SA`,
     `TF_STATE_BUCKET`, `GCP_REGION`, `USER_ACCESS`, `ADMIN_ACCESS`, `GMAIL_USER`, `TELEGRAM_TOKEN_SECRET` (and the
     older `WEB_ALLOWED_EMAILS`, `ADMIN_EMAILS` if set). Once `GCP_PROJECT_ID` is gone, the `infra` workflow does
     nothing, and `weekly.yml` would run the weekly load on GitHub again.
   - To stop the weekly load too: Actions -> **Weekly data** -> ... -> Disable workflow (and **BYMA live API**, the daily
     smoke test, if you like), then delete the secrets `NEON_DATABASE_URL`, `HF_TOKEN`, `GMAIL_USER`,
     `GMAIL_APP_PASSWORD`, `TELEGRAM_BOT_TOKEN` and the variable `HF_DATASET`.
   - Settings -> Environments: delete `gcp`. The rulesets can stay; they only protect `main` and the tags.
5. **Telegram.** The bot token was in Secret Manager (deleted in step 2) and maybe in a GitHub secret (step 4), but the
   bot still exists. In Telegram, message [@BotFather](https://t.me/BotFather): `/revoke` makes the token useless, or
   `/deletebot` removes the bot. Each person's chat id lived in Neon (step 7).
6. **Gmail.** Delete the app password named for OpenBYMA at
   [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). Copies of it were in Secret Manager
   (step 2) and maybe in GitHub (step 4); revoking it here makes any copy left anywhere useless.
7. **Neon** (the app database: users, holdings, trades, alerts, strategies, settings, runs). Nothing above touches it.
   To keep a copy first: `pg_dump "<connection string>" > openbyma.sql`. Then, in the Neon console, the project's
   Settings -> **Delete project**. Remove the connection string from your local `.env` too.
8. **Hugging Face** (only if you used the GitHub weekly load before Google Cloud): delete the private dataset
   (`HF_DATASET`) and the write token at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens).
9. **Your laptop.** `make clean` deletes `data/` (the local app database, warehouses and snapshot).

**Locking it down in an emergency.** `gcloud iam service-accounts disable terraform-deployer@<project-id>.iam.gserviceaccount.com`
cuts GitHub off from Google at once. Re-enable it only after checking the trust condition
(`gcloud iam workload-identity-pools providers describe github --location=global --workload-identity-pool=github
--format='value(attributeCondition)'`) and the rulesets.

## Why not AWS Amplify (checked December 2026)

AWS Amplify was considered as a second deployment and turned down. Amplify Gen 3 (the $0 Basic plan) hosts the UI with
serverless PostgreSQL and sign-in, but has no cron jobs, no standalone functions and runs custom server code in Node.js
only, so the Python API (FastAPI, the DuckDB warehouse, dbt, the pipelines) and the weekly job would still need Cloud
Run. Basic also caps builds and server code at 5 vCPU-hours a month, the database at 1 GB per branch, and pauses the
backend after 7 days without activity. Amplify Gen 2 can run the API and the weekly job as Python Lambdas (billed as
plain AWS services, not the Amplify plan), but it means replacing IAP sign-in with Cognito, starting UI pipelines as
their own Lambda calls (Lambda freezes the process after each response) and building outside Amplify's Git builds. That
is a second platform to maintain for no gain over this one. Sources: [Amplify plans and
limits](https://docs.aws.amazon.com/amplify/latest/userguide/pricing.html), [the Gen 3
backend](https://docs.aws.amazon.com/amplify/latest/userguide/backend-how-it-works.html).

## Security review of the pattern (from just-transit)

Adopted as is: keyless CI (WIF with repository id, owner id, actor id, workflow, event and protected-ref checks), a
private versioned state bucket, actions pinned by SHA, sensitive variables (billing account, emails) kept out of plans
that a public repository's run summaries show, plans redone in the apply job instead of uploaded as artifacts, IAP in
front of the only public endpoint, the default network and default compute account removed (here by the optional `harden-project.sh`, after asking), a required-reviewer
environment for applies, and offline checks (fmt, validate, mocked plan tests, Checkov) on PRs.

Changed here: the deployer can't create service accounts or change who may use them. `bootstrap.sh` makes the app's
four accounts and lets the deployer "act as" those only; Terraform just looks them up (`iam.serviceAccountViewer`).
On buckets it has a custom role without object access (it can't read the snapshot), plus the objects of the state
bucket. On secrets, a custom role that looks them up and shares them but can't read a value. No Compute roles at all
(no VMs or networks here). Values are entered in Cloud Shell, never in Terraform or GitHub. It still holds admin roles
for Cloud Run, Artifact Registry, Scheduler, IAP and service usage, and could grant itself object access on a bucket
through the bucket's IAM policy; the GitHub trust condition, the rulesets and the `gcp` environment approval remain
the real boundary.
