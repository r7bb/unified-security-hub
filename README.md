# Unified Security Hub

Source code and API security in one cloud platform. CS 6620 Cloud Computing, Group 2.

**Team:** Rohit Biju (Track A, platform and pipeline) and Allen Febi Mariaantony Alphonsa (Track B, scanners and dashboard).

Coding agents follow [AGENTS.md](AGENTS.md). Branches, checks, and review rules are in [CONTRIBUTING.md](CONTRIBUTING.md). Learner Lab deploy steps are in [docs/runbooks/learner-lab.md](docs/runbooks/learner-lab.md).

A pull request webhook, a dashboard zip upload, or a registered API URL starts a scan. The job goes through SQS to a dispatcher Lambda, which launches isolated Fargate workers (SAST and Pentest). Workers write raw reports to S3. A processor Lambda converts them to SARIF, fingerprints every finding, compares with the last scan, fails the PR only for new high severity findings, and emails alerts through SNS. One dashboard shows findings, history and trends.

```text
GitHub PR ┐                                         ┌ SAST worker (Fargate)    ┐
Dashboard ┼→ ALB → ECS API → SQS → Dispatcher Lambda ┤                          ├→ S3 reports → Processor Lambda ┬→ DynamoDB
          │          └ presigned S3 uploads  (DLQ)   └ Pentest worker (Fargate) ┘                                ├→ GitHub PR status
          └ registered API target                                                                              └→ SNS email
```

## Where things stand

New here? Read **[START_HERE.md](START_HERE.md)** first.

The live tracker with checkboxes and the session log is **[docs/PROGRESS.md](docs/PROGRESS.md)**. Read it first.

| Track | Owner | Status |
| --- | --- | --- |
| A. Platform and pipeline (Terraform, API, queue, dispatcher, processor, PR gate, alerts) | Rohit | Code scaffolded and core library tested. Not deployed yet. |
| B. Scanners and dashboard (SAST and Pentest images, dashboard UI, benchmark, correlation) | Allen | Console shell is in `dashboard/`. Workers are still stubs. |
| Shared (threat tests, demo, report) | Both | 4 of 6 STRIDE rows already have tests. |

## Repo map

```text
AGENTS.md             Rules for coding agents. CLAUDE.md points here.
CONTRIBUTING.md       Branches, local checks, and pull request review.
core/ush_core/        Shared pure Python library, fully unit tested. Both tracks use it.
  safe_zip.py           zip slip and zip bomb protection
  webhook.py            GitHub HMAC SHA256 verification
  fingerprint.py        stable finding identity
  normalize.py          scanner output to Findings and SARIF 2.1.0
  lifecycle.py          NEW, OPEN, FIXED, REGRESSED, SUPPRESSED and the PR gate
  targets.py            pentest target URL safety and ownership tokens
  envelope.py           the raw report format workers write
services/api/         FastAPI app on ECS (REST API, presigned uploads)                [Rohit]
services/webhook/     Lambda: GitHub PR webhook behind the ALB, fetches the PR source [Rohit]
services/reaper/      Lambda: ends crashed, stuck or overrunning scans                [Rohit]
services/dispatcher/  Lambda: SQS to ECS RunTask with a concurrency cap               [Rohit]
services/processor/   Lambda: S3 report to SARIF, lifecycle, gate, GitHub, SNS        [Rohit]
workers/sast/         SAST Fargate image (stub)                                        [Allen]
workers/pentest/      Pentest Fargate image (stub)                                     [Allen]
dashboard/            Next.js console. Server calls C6 through /bff.              [Allen]
benchmark/            Seeded test repo and Juice Shop runs (not started)               [Allen]
infra/terraform/      Whole stack as code, Learner Lab friendly                        [Rohit]
scripts/              build_lambdas, push_images, create_secrets
tests/                Unit and threat tests for ush_core
docs/                 PROGRESS, CONTRACTS, DECISIONS, THREAT_MODEL, runbooks
CLAUDE.md             Loads AGENTS.md for Claude Code
```

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
make test                      # unit and threat tests

# AWS Learner Lab: start the lab, paste credentials into ~/.aws/credentials
cp infra/terraform/terraform.tfvars.example infra/terraform/terraform.tfvars
make secrets                   # webhook secret, API key, GitHub token into SSM
make plan && make apply        # pipeline only; set enable_api = true for the ALB and API service
make images                    # build and push worker and API images to ECR
make destroy                   # end of every session, Learner Lab credits are limited
```

## Docs

* [docs/PROGRESS.md](docs/PROGRESS.md) task list per person, session log, handoff notes
* [docs/CONTRACTS.md](docs/CONTRACTS.md) interfaces between the two tracks. Change only together.
* [docs/DECISIONS.md](docs/DECISIONS.md) design decisions and open questions
* [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) STRIDE rows mapped to code and tests
