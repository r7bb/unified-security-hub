# Coding agent rules

These rules apply throughout this repository. Follow the README in the directory
you are editing. Humans use [CONTRIBUTING.md](CONTRIBUTING.md). Task status
lives in [docs/PROGRESS.md](docs/PROGRESS.md). Interfaces live in
[docs/CONTRACTS.md](docs/CONTRACTS.md).

## Working with two contributors

- Before coding, inspect the current branch, working tree, relevant instructions,
  and existing implementation. When remote access is available, fetch `origin`
  and inspect open pull requests for overlapping work. Report unavailable remote
  access instead of assuming the checkout is current.
- Rohit Biju (`r7bb`) owns Track A: `infra/`, `services/`, `scripts/`, and the
  lifecycle, gate, and webhook code in `core/`. Allen (`all3n2601`) owns Track B:
  `workers/`, `dashboard/`, `benchmark/`, and parsers in `core/ush_core/normalize.py`.
  Work on that person's open tasks in `docs/PROGRESS.md`, in order, unless told
  otherwise.
- Stay inside the active track. When a change in the other track is required,
  write a handoff in the `docs/PROGRESS.md` session log instead of editing those
  folders.
- Give each task one branch. If the other contributor is changing the same
  behavior or a shared file (`core/`, `docs/CONTRACTS.md`, `Makefile`, CI), flag
  the overlap before making an incompatible change.
- Start task branches from the latest `origin/main`. Preserve local work. Never
  reset, stash, delete, or overwrite the other contributor's changes without
  their authorization.
- Sync with `origin/main` before the final verification. Merge main into a
  published branch unless the user explicitly requests a rebase. Resolve
  conflicts by understanding both changes, then rerun the affected checks.
- `docs/PROGRESS.md` is shared. On a conflict, keep both session-log entries,
  newest first.

## Shared interfaces

- Preserve existing patterns and reuse `core/ush_core`. Avoid duplicate helpers,
  unrelated dependency upgrades, and repository-wide formatting.
- Treat `docs/CONTRACTS.md`, Terraform variables and outputs, the raw report
  envelope, CI, and the Makefile as shared interfaces. Update contracts,
  producers, consumers, tests, and docs in the same change. Flag a breaking
  contract change before implementing it when it exceeds the agreed task.
- `core/ush_core` is pure Python. AWS calls live in `services/` and `workers/`
  only. In the API they go through `services/api/app/store.py`.
- Lambdas depend only on boto3 and the standard library. `scripts/build_lambdas.sh`
  copies `ush_core` next to each handler. Keep that packaging working.
- Add a dependency only when the standard library or existing code cannot do the
  job. Explain it in the pull request.
- Keep secrets out of code, tests, logs, Terraform state, SARIF, DynamoDB items,
  and commits. Document new configuration with placeholders in `.env.example`.
  Secrets are written to SSM by `scripts/create_secrets.sh`.
- Fix failing checks at the cause. Distinguish pre-existing failures from new
  ones. Record a new design choice in `docs/DECISIONS.md` with the next D number.

## Code quality

- Give each function and module one responsibility. Use the domain names already
  in the contracts: job, target, finding, fingerprint, gate, envelope.
- Python 3.12, type hints, Ruff line length 120. Format touched code only.
  Remove unused imports, dead code, and debug output introduced by the task.
- Validate external data at the boundary: webhook signatures, zip members, target
  URLs, and scanner reports. Handle expected failures with context. Retry only
  retryable operations, with a bound and an idempotency story. S3 events and SQS
  messages can arrive twice; handlers must tolerate that.
- Test public behavior and the edge cases that matter: invalid input, hostile
  archives, forged webhooks, unsafe targets, and gate decisions. Core tests do
  not mock. Service tests use moto or small fakes, not live AWS. Add a regression
  test with every bug fix.
- Keep a new TODO specific and tied to a task id in `docs/PROGRESS.md`.

## Security product rules

Submitted code is analyzed, never executed, imported, built, or installed.

- Pentest only targets that are registered, pass `validate_target_url`, and have
  a verified ownership token. Use a Juice Shop instance this project hosts, or
  IP literals in unit tests. Never point a scanner at a third-party host.
- Leave `safe_zip.py`, `targets.py`, `webhook.py`, and the pull-request gate at
  least as strict as the tests require. Every row in `docs/THREAT_MODEL.md`
  needs a test before the demo.
- Workers run as non-root, with a read-only root filesystem, and write only to
  `/scratch`. SAST tasks have no path to the public internet for rule downloads;
  bake rules into the image.

## AWS deploy paths

These paths are the deploy contract. `Makefile`, `.github/workflows/ci.yml`,
`.gitignore`, the Dockerfiles, and `scripts/build_lambdas.sh` all use them.

| Path | What deploy uses it for |
|---|---|
| `infra/terraform/` | `terraform -chdir=infra/terraform` for plan, apply, and destroy |
| `services/dispatcher/`, `services/processor/` | Zipped by `scripts/build_lambdas.sh` into `build/` |
| `services/api/` | API image, built from the repo root |
| `workers/sast/`, `workers/pentest/` | Fargate images, built from the repo root because they copy `core/ush_core` |
| `core/ush_core/` | Library copied into Lambda zips and scanner images |

Change one of these paths only in a change that updates every reference, then
rerun `make test` and the Terraform CI commands. Region is `us-east-1`. Learner
Lab cannot create IAM roles: Lambda and ECS use the existing `LabRole`, and EC2
uses `LabInstanceProfile`. Never add `aws_iam_role` or `aws_iam_policy`.

Keep `enable_api = false` until the API task needs the load balancer. Fixed
hourly cost (NAT gateway, interface endpoints, a larger instance) needs a note
in the session log before it is added. Credentials expire; when AWS calls fail
with expired tokens, stop and ask for fresh Learner Lab credentials. End an AWS
session with `make destroy`.

Terraform uses one file per concern and `local.name` (`ush`). Run
`terraform fmt` on touched files.

## Console

The dashboard is a Next.js app in `dashboard/`. Allen owns that directory.
Rohit owns the API routers, `infra/terraform/api.tf`, and image push. Both of
you read this section before changing either side.

- Pages live under `app/(console)` and only render a feature from `features/`.
  shadcn primitives stay in `components/ui`. A new screen is a route, a feature
  component, and a TanStack Query hook.
- `lib/api/client.ts` is the only browser code that calls the hub. It fetches
  `/bff/...`. `app/bff/[...path]/route.ts` checks the session cookie and calls
  FastAPI with `X-API-Key`. The key is `API_KEY` on the server. It is never a
  `NEXT_PUBLIC_` variable.
- Zustand `stores/selection.ts` stores the selected project and branch. Server
  data stays in TanStack Query.
- Sign-in is `DASHBOARD_PASSWORD` and an httpOnly cookie signed with
  `SESSION_SECRET`. Both values are SSM parameters written by
  `scripts/create_secrets.sh`.
- The ALB sends `/api/*` and `/health` to the API on port 8000, and
  `/webhooks/*` to the webhook Lambda (`services/webhook/`, D18). Everything else, including `/`, `/login`, `/bff`, and `/healthz`, goes to the
  console on port 3000. A new FastAPI route keeps the `/api` prefix. A new
  Next route stays off that prefix.
- DynamoDB remains the database. `services/api/app/store.py` remains the only
  AWS client in the API. New routes go in `services/api/app/routers/`.
- Local UI: `docker compose -f deploy/compose/compose.yaml up --build`.
  Production images: `scripts/push_images.sh`, including `web`.

## Session ritual

Start:

1. Read `docs/PROGRESS.md` and `git log --oneline -15`.
2. Run `make test`. A failure here is the first task.
3. State the task id and its acceptance check, then start.

End:

1. Run `make test` and `ruff check core services workers tests`. If `dashboard/`
   changed, also run `npm run typecheck` and `npm run lint` there.
2. Add a session-log entry at the top of `docs/PROGRESS.md`: date, who, what
   landed, what is still unverified, and the next step for each person. Tick a
   box only when its acceptance check passed.
3. If an interface changed, update `docs/CONTRACTS.md` and say so in the log.

## Branches, commits, and pull requests

- Work on a branch and open a pull request. Agents do not push directly to `main`.
- Name branches `<owner>/<task>-<short-description>`: `rohit/a2-first-deploy`,
  `allen/b1-sast-worker`.
- Commit titles start with the task id: `B1: run semgrep in the sast worker`.
  Pull request titles use the same form.
- Use one open pull request per task. Put review fixes on that branch.
- Run the checks in `.github/workflows/ci.yml` before pushing: `make check` runs
  `python -m pytest -q`, `ruff check core services workers tests scripts`,
  `terraform fmt -check`, Pyright and markdownlint. Keep all of them at zero
  warnings. For Terraform changes, also
  run `./scripts/build_lambdas.sh`, `terraform -chdir=infra/terraform fmt -check`,
  `terraform -chdir=infra/terraform init -backend=false`, and
  `terraform -chdir=infra/terraform validate`. For `dashboard/` changes, run
  `npm run typecheck`, `npm run lint`, and `npm run build` in that directory.
- Documentation-only changes need accurate paths and Markdown. Application tests
  are required when executable behavior also changes.
- Push a verified milestone. Leave unverified work local unless the user asks
  for a draft, and say which check did not run.
- Squash merge. The squash title is the pull request title. The other teammate
  reviews before merge. Shared files (`core/`, `docs/CONTRACTS.md`, `Makefile`,
  `.github/`) need both reviewers. Authors do not approve their own pull request.
- Describe what changed, why, and which checks passed. State skipped checks
  plainly. At handoff, state the branch, the files, the verification, and what
  is still open.
