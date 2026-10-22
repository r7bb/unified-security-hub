# CLAUDE.md

Guidance for Claude Code working in this repo. Read this file fully, then `docs/PROGRESS.md`, before doing anything.

## Project

Unified Security Hub: one AWS platform that runs SAST on source code and Pentest scans on owned APIs, deduplicates findings across scans, gates GitHub PRs on new high severity findings, and shows everything in one dashboard. Course project for CS 6620 Cloud Computing (Northeastern), Group 2.

Architecture: ALB → EC2 (FastAPI) → SQS (+DLQ) → dispatcher Lambda → ECS Fargate workers → S3 raw report → processor Lambda → DynamoDB, GitHub status, SNS. Terraform defines everything. Details in `README.md` and `docs/CONTRACTS.md`.

## Team and ownership

| Person | Track | Owns |
|---|---|---|
| Rohit Biju (GitHub `r7bb`) | A, platform and pipeline | `infra/`, `services/`, `scripts/`, `core/` lifecycle, gate, webhook |
| Allen Febi Mariaantony Alphonsa (GitHub `all3n2601`) | B, scanners and dashboard | `workers/`, `dashboard/`, `benchmark/`, parsers in `core/ush_core/normalize.py` |

Both teammates use Claude Code. At the start of a session, if it is not clear who you are working with, ask once. Then work only on that person's open tasks in `docs/PROGRESS.md`, in order, unless told otherwise. Do not edit the other track's folders without saying so first; if a change there is needed, write it as a handoff note in the session log instead.

## Start of every session

1. `git checkout main && git pull`, then create a branch for the task: `rohit/a2`, `allen/b1`, and so on.
2. Read `docs/PROGRESS.md` (task list and the newest log entry) and `git log --oneline -15`.
3. Run `make test`. If it fails, fixing it comes first.
4. State the task you are picking up and its acceptance check, then start.

## End of every session

1. Run `make test` and `ruff check core services workers tests`.
2. Add a new entry at the top of the session log in `docs/PROGRESS.md`: date, who, what was done, what is not yet verified, next steps for each person. Tick boxes only when the acceptance check actually passed.
3. If you changed an interface, update `docs/CONTRACTS.md` and flag it in the log for the other teammate.
4. New design choices go in `docs/DECISIONS.md` with the next D number.
5. Commit on the task branch with a short imperative message that starts with the task id, for example `A3: add processor smoke test`.
6. Push the branch and open a PR into `main`. Merge only after CI is green and the PR has been reviewed. Never commit or push directly to `main`.

## Commands

```bash
make test        # pytest, unit and threat tests (pythonpath includes core/)
make lint        # ruff + terraform fmt check
make build       # package Lambdas into build/ (needed before plan or apply)
make plan        # terraform init + plan
make apply       # deploy to AWS Learner Lab
make images      # build and push sast, pentest, api images to ECR
make secrets     # write webhook secret, API key, GitHub token to SSM
make destroy     # always at the end of an AWS session
```

## Environment constraints (AWS Academy Learner Lab)

* Region `us-east-1` only.
* No IAM role creation. Every Lambda and ECS task uses the existing `LabRole` (`data.aws_iam_role.lab`). EC2 uses `LabInstanceProfile`. Never add `aws_iam_role` or `aws_iam_policy` resources.
* Credentials expire every few hours. If AWS calls fail with expired tokens, stop and ask the human to refresh them; do not work around it.
* Credits are limited. Keep `enable_api = false` until task A5. Remind the human to `make destroy` at the end.
* Cost target is about 35 USD per month; flag anything that adds a fixed hourly cost (NAT gateway, interface endpoints, larger instances) before adding it.

## Hard rules (security product, so these are not negotiable)

* Never execute, import, build or install submitted code anywhere. Scanners analyze files only.
* Pentest only targets that are registered, pass `validate_target_url`, and have a verified ownership token. Never point a scanner at a third party host, including in tests and examples. Use OWASP Juice Shop that we host, or IP literals in unit tests.
* No secrets in the repo, Terraform state, logs, SARIF, or DynamoDB. Secrets come from SSM at runtime.
* Do not loosen `safe_zip.py`, `targets.py`, `webhook.py` or the gate logic unless a test proves the new behavior is still safe. Every threat in `docs/THREAT_MODEL.md` needs a test.
* Workers stay non root with a read only root filesystem and write only to `/scratch`.

## Code conventions

* Python 3.12, type hints, ruff line length 120. Keep functions small and readable for a student team.
* `core/ush_core` is pure Python with no AWS calls and full unit tests. AWS calls live in `services/*` and `workers/*` only; in the API they go through `app/store.py`.
* Lambdas use only boto3 and the standard library, so they deploy as plain zips. `scripts/build_lambdas.sh` copies `ush_core` next to each handler.
* Terraform: one file per concern, resource names use `local.name` (`ush`), run `terraform fmt` before committing.
* Tests: add or update tests with every behavior change. Mock nothing in `core`; for services prefer moto or small fakes over live AWS in unit tests.
* Keep handlers idempotent. S3 events and SQS messages can arrive twice.

## Writing style for docs and commit messages

Concise, warm, professional, human sounding. No hyphens or em dashes in prose (write "high severity", "read only", "end to end"). Use `*` for bullet points. Code, paths and identifiers stay as they are.

## Current state (keep this short; the log in PROGRESS.md is the detail)

* Scaffold done on 2026-10-22. Core library has 40 passing tests.
* A1 done: repo `r7bb/unified-security-hub` is live and CI is green. Nothing deployed yet.
* Rohit's next task: **A2 first deploy** (needs Learner Lab credentials).
* Allen's next task: **B1 SAST worker** with the course `sast/` scanner (see D12), built and tested locally with Docker against the contracts.
