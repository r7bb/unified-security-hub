# Unified Security Hub

Source code and API security in one cloud platform. CS 6620 Cloud Computing, Group 2.

**Team:** Rohit Biju (Track A, platform and pipeline) and Allen Febi Mariaantony Alphonsa (Track B, scanners and dashboard).

Coding agents follow [AGENTS.md](AGENTS.md). Branches, checks, and review rules are in [CONTRIBUTING.md](CONTRIBUTING.md). Learner Lab deploy steps are in [docs/runbooks/learner-lab.md](docs/runbooks/learner-lab.md).

A pull request webhook, a console zip upload, or a registered pentest target starts a scan. The job goes through SQS to a dispatcher Lambda, which launches one isolated Fargate task per scan type (SAST and Pentest) in private subnets with no route to the internet. Workers write raw reports to S3. A processor Lambda converts them to SARIF, fingerprints every finding, compares with the last scan, fails the PR only for new high severity findings, and emails alerts through SNS. A reaper Lambda ends any scan whose task crashed, hung or overran, so every scan finishes `COMPLETED` or `FAILED` (D16). The console shows findings, history and trends.

```text
GitHub PR ──┐
Browser ────┴→ ALB (public subnets)
               ├ /webhooks/*      → Webhook Lambda (D18) ──┐
               ├ /api/*           → API ───────────────────┴→ SQS (DLQ) → Dispatcher Lambda, claims each scan once (D17)
               └ everything else  → console (same ECS service; calls the API)                  │ ECS RunTask
                                                                                               ▼
               Private subnets, no NAT gateway (VPC endpoints for S3, ECR and Logs)
                 SAST task (Semgrep, Gitleaks)          Pentest task (ZAP) → Juice Shop, our own verified target
                                    │ raw report to S3
                                    ▼
               Processor Lambda → DynamoDB jobs and findings, SARIF in S3, GitHub PR status and comment, SNS email
               Reaper Lambda, every 5 minutes → error report for a crashed, stuck or overrunning scan
```

The browser uploads a zip straight to S3 with a presigned POST. The Lambdas run outside the VPC, which is why no NAT gateway is needed (D15). Every log line and task carries the job ID (D21); `scripts/trace_job.sh <job_id>` follows one scan through the whole pipeline.

## Where things stand

New here? Read **[START_HERE.md](START_HERE.md)** first.

The live tracker with checkboxes and the session log is **[docs/PROGRESS.md](docs/PROGRESS.md)**. Read it first.

| Track | Owner | Status |
| --- | --- | --- |
| A. Platform and pipeline (Terraform, API, queue, dispatcher, processor, reaper, PR gate, alerts) | Rohit | Runs on AWS: one apply, private workers, every scan ends, alert email within a minute. Open: the PR gate on a real repository (A6, A12) and the burst p95 target (A8). |
| B. Scanners and console (SAST and Pentest images, console, benchmark, correlation) | Allen | SAST and Pentest images run on AWS; the console covers upload, scans, findings with suppress, and targets. Runs on AWS in a browser: upload, scan, findings with suppress, targets, trends. Open: the benchmark's Juice Shop half (B5), which would give an independent detection rate. |
| Shared (threat tests, demo, report) | Both | Every STRIDE row has tests; the request-flood part of T5 waits on A8. |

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
workers/sast/         SAST Fargate image: Semgrep and Gitleaks, project rules baked in [Allen]
workers/pentest/      Pentest Fargate image: ZAP baseline against verified targets     [Allen]
dashboard/            Next.js console. Its server calls C6 through /bff.               [Allen]
benchmark/            Seeded app and detection-rate script (SAST half done)            [Allen]
infra/terraform/      Whole stack as code, Learner Lab friendly                        [Rohit]
scripts/              build_lambdas, push_images, create_secrets, trace_job, load_test, enqueue_scan
tests/                Unit, service (moto) and threat tests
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
terraform -chdir=infra/terraform apply -var enable_api=false   # base stack and ECR repositories
make images                    # build and push worker, API and console images to ECR
make apply                     # with enable_api = true: ALB, API and console
make destroy                   # end of every session, Learner Lab credits are limited
```

## Docs

* [docs/PROGRESS.md](docs/PROGRESS.md) task list per person, session log, handoff notes
* [docs/CONTRACTS.md](docs/CONTRACTS.md) interfaces between the two tracks. Change only together.
* [docs/DECISIONS.md](docs/DECISIONS.md) design decisions and open questions
* [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) STRIDE rows mapped to code and tests
