# Progress and handoff

Update this file at the end of every work session (human or Claude Code). Newest log entry on top. Check a box only when its acceptance check passes.

## Work split

**Rohit, Track A: platform and pipeline.** Everything a job passes through on its way in and out: Terraform, API, queue, dispatcher, processor, finding lifecycle, PR gate, alerts, monitoring, load test.

**Allen, Track B: scanners and experience.** Everything that finds vulnerabilities or shows them: SAST and Pentest worker images, the Juice Shop target, dashboard UI, detection benchmark, correlation stretch goal.

The two tracks meet only at the contracts in [CONTRACTS.md](CONTRACTS.md). Allen can build and test workers locally with Docker while Rohit brings the pipeline up, then plug in.

## Track A, Rohit

* [x] **A0 Scaffold.** Repo layout, core library, API, dispatcher, processor, Terraform, scripts, CI. *Check: 40 unit and threat tests pass.*
* [x] **A1 Local verification.** `pip install -r requirements-dev.txt`, `make test`, `ruff check`, `terraform fmt` and `terraform validate`. Fix anything they flag (Terraform was written without a local terraform binary, so expect small fmt fixes). *Check: CI is green on GitHub.*
* [ ] **A2 First deploy, pipeline only** (`enable_api = false`). *Check: bucket, three tables, queue plus DLQ, SNS, ECR repos, ECS cluster, both Lambdas exist in Learner Lab.*
* [ ] **A3 Processor smoke test.** Write `scripts/smoke_processor.py`: create a job item, upload a canned `sast.raw.json` envelope (reuse the Semgrep sample from `tests/test_normalize.py`), then assert findings rows, the SARIF file and job `COMPLETED`. Run it twice: second run must show zero NEW. *Check: script passes against real AWS.*
* [ ] **A4 Fake worker end to end.** A tiny image `workers/fake/` that writes a canned envelope to `REPORT_KEY`. Push as `ush/sast:latest`, enqueue a job, watch dispatcher to Fargate to processor. *Check: job goes QUEUED, RUNNING, COMPLETED in under 60 s from submit to running container.*
* [ ] **A5 API live** (`enable_api = true`). Push the API image, hit `/health` through the ALB, run the dashboard flow with curl: create scan, presigned upload, start, poll. *Check: curl walkthrough recorded in this log.*
* [ ] **A6 GitHub PR gate.** Test repo under `r7bb`, webhook to `/webhooks/github`, token in SSM. *Check: a PR adding a seeded SQL injection gets a failing `ush/sast` status and a summary comment; a clean PR passes.*
* [ ] **A7 Task crash handling** (DECISIONS D7). EventBridge rule on ECS task STOPPED with a non zero exit marks the scan FAILED and alerts. *Check: a worker that exits 1 without writing a report still ends the job as FAILED.*
* [ ] **A8 Monitoring and load.** Alarms on DLQ, queue age, Lambda errors. Burst of 20 scans. *Check: API p95 at most 300 ms, no lost jobs, alert email within 1 min.*
* [ ] **A9 SAST no internet egress** (D4). Private subnets, S3 gateway endpoint, ECR and Logs interface endpoints. *Check: a SAST task cannot reach github.com but still completes.*

## Track B, Allen

* [ ] **B1 SAST worker.** Use the course provided `sast/` scanner (see D12; Semgrep and Gitleaks are placeholders). Pin versions, bake rules into the image (no internet at scan time), keep the non root user and `/scratch` only writes. If you add a tool, add its parser and a test in `core/ush_core/normalize.py`. *Check: `docker run` against a sample zip with `--read-only` writes a valid envelope that `parse_envelope` reads.*
* [ ] **B2 Pentest worker and target.** ZAP scan, time boxed, recheck the target with `validate_target_url` first. Host OWASP Juice Shop (EC2 or a Fargate service) and serve the verification token file. *Check: envelope with a `zap` section that `parse_zap` reads, against Juice Shop only.*
* [ ] **B3 Images in ECR.** `scripts/push_images.sh sast pentest` after Rohit's A2. Run each once with `aws ecs run-task`. *Check: both reach COMPLETED through the real pipeline.*
* [ ] **B4 Dashboard.** Next.js app in `dashboard/` (Tailwind, shadcn, TanStack Query, Zustand for the selected project and branch). Sign-in is an httpOnly cookie; the server calls C6 through `/bff`. Views: submit scan with zip upload, job list, findings with suppress, trends (open highs, mean time to remediate), target register and verify. *Check: whole demo flow in a browser against the deployed API, no curl.*
* [ ] **B5 Benchmark.** A test repo with known seeded vulnerabilities and an expected findings list, plus a Juice Shop run. Script that computes detection rate. *Check: at least 70 percent of seeded issues detected; zero NEW on a rescan of unchanged code.*
* [ ] **B6 Stretch: correlation.** Map Express, Flask and Spring routes to endpoints, match SAST and Pentest by endpoint plus CWE, assign P1 to P3.

## Shared

* [ ] **S1 Threat tests.** One test per STRIDE row (see THREAT_MODEL.md). Done: T1, T2, T5 (zip), T6. Left: T3 repudiation, T5 request flood, T6 container escape checks.
* [ ] **S2 Demo script** for the final presentation, rehearsed end to end.
* [ ] **S3 Final report and slides.** Course deliverables: public UI with a scan button, sample scan report, network diagram, security posture explanation.
* [ ] **S4 Cost check** against the 35 USD per month estimate using Learner Lab spend.

## Session log

### 2026-10-24, Rohit (with Claude), warnings cleared

#### Done

* pytest: the 404 warnings were all botocore's own `datetime.utcnow()`; that one is filtered and every other warning is now an error. That surfaced three unclosed files in tests, now fixed.
* markdownlint: 0 across 35 files. `.markdownlint.jsonc` turns off line length (docs use one line per paragraph) and allows repeated headings under different parents. Log entries use `#### Done` headings, START_HERE steps are real headings, and the rest were blank line and fence fixes.
* Pyright: 0 errors with `[tool.pyright]` in `pyproject.toml` (venv and import roots, so VS Code resolves imports). boto3 resources are annotated `Any` because boto3 ships no types; test fixtures and one old `**dict` fixture are typed.
* ruff, `terraform validate`, dashboard ESLint and typecheck: clean. shellcheck is not installed here, so shell scripts only had `bash -n` and stub runs.

### 2026-10-24, Rohit (with Claude), A8 tracing and alarms

#### Done

* `scripts/trace_job.sh <job id> [hours]`: job item, ECS tasks (stop code, reason, exit code), S3 objects, and a Logs Insights query for the job ID across the webhook, dispatcher, worker, reaper, processor and API log groups. Validates the ID as a UUID before using it in the query. Tested under macOS bash 3.2 with a stub `aws`, which caught `GROUPS` being a reserved bash variable.
* Scan tasks are tagged `job_id` and `scan_type`, since `startedBy` cuts the ID.
* `monitoring.tf`: Lambda log groups with 14 day retention, alarms on errors in each Lambda, queue messages older than 10 minutes, reaper failures and stuck scans (metric filters on the reaper log), and ALB 5xx. The dead letter queue alarm already existed.
* Review fixes: the trace script checks the job ID as a whole string (a newline could slip past `grep`), bounds HOURS to 1 to 336, exits cleanly before any log group exists, finds the bucket only when it needs it, and prints one line per log event; the Lambdas are created after their log groups.
* Simplification from D21: no JSON logging. Every log line about a job already contains its UUID, so a text search across log groups traces it.

**Not yet verified:** on AWS. The load test half of A8 (burst of 20 scans, p95, no lost jobs) is still open and needs A5.

**Next for Rohit:** Learner Lab credentials, then `make state`, A2 and the AWS checks for A7, A9 to A13.
**Handoff for Allen:** none.

### 2026-10-24, Rohit (with Claude), A9 private network

#### Done

* `network.tf`: our own VPC (10.20.0.0/16) in `us-east-1a` and `us-east-1b` with public subnets (ALB, API and console service) and private subnets with no internet route. The default VPC is no longer used.
* The S3 gateway endpoint is always on (free). `enable_private_workers = true` adds ECR API, ECR Docker and Logs interface endpoints in one private subnet (about 22 USD a month if left on) and moves workers there without a public IP.
* Worker egress is now separate rules: public mode keeps HTTPS anywhere (and HTTP for pentest); private mode allows only HTTPS to the endpoints and the S3 prefix list, plus pentest to `var.pentest_target_ports` (3000) in the private subnets only (Juice Shop, D13). The dispatcher takes `ASSIGN_PUBLIC_IP` from Terraform.
* Review fixes: the endpoints accept HTTPS from the whole VPC, because private DNS also routes the API task's ECR pulls and logs through them (otherwise the API service breaks when both flags are on); the S3 endpoint policy allows only our bucket and ECR's layer bucket; public subnets no longer auto assign public IPs. Accepted residual risk: DNS through the VPC resolver is not blocked, which matters only if submitted code ever ran, and it never does.
* Outputs `vpc_id` and `private_subnet_ids` for Juice Shop. Runbook has a private workers section.

**Not yet verified:** on AWS. A9's check (a private SAST task cannot reach github.com but completes) and whether Learner Lab allows interface endpoints both need a deployed stack.

**Next for Rohit:** A8 tracing and alarms.
**Handoff for Allen:** host Juice Shop in `private_subnet_ids` on port 3000 (or update `pentest_target_ports`). ZAP must not try to download add-on updates at start, since the private subnet has no internet. The pentest target check still blocks private addresses; D13's VPC CIDR allowlist in `targets.py` is open and needs both of us.

### 2026-10-24, Rohit (with Claude), A13 API and console on ECS

#### Done

* The EC2 instance and its user data script are gone. One ECS Fargate service runs the API (8000) and console (3000) containers in one task, on its own `ush_web` cluster so it never counts against the scan cap or wakes the reaper. ECS restarts a failed task, and a deployment circuit breaker rolls back a bad image.
* The console's `API_KEY`, `DASHBOARD_PASSWORD` and `SESSION_SECRET` come from SSM through the task definition's `secrets`, so no value is in Terraform or a shell script (the `$$` bug from PR #2 cannot recur). The console reaches the API on `localhost:8000` inside the task.
* Target groups use `target_type = "ip"`. The task runs in the default VPC's public subnets with a public IP so it can pull from ECR without a NAT; its security group still accepts only the ALB.
* `api_instance_type` is replaced by `service_cpu` (512), `service_memory` (1024) and `service_desired_count` (1). Docs updated.

**Not yet verified:** on AWS (A13's check: stop the task, a new one comes up and `/health` recovers). LabRole reading SSM `SecureString` secrets as the execution role is assumed, not tested.

**Next for Rohit:** A9 private network.
**Handoff for Allen:** the console now runs in an ECS task beside the API; nothing changes in `dashboard/`.

### 2026-10-24, Rohit (with Claude), A12 webhook Lambda

#### Done

* New `services/webhook/` Lambda behind the ALB at `/webhooks/*` (D18). It checks the HMAC on the raw body (base64 bodies too), creates the job, answers 202, and fetches the PR zip in an async call to itself. A failed fetch writes an error report, so the PR gets a failing status; before, the job was marked FAILED and the PR waited forever. `QUEUED` is only set from `FETCHING_SOURCE`, so a job the reaper failed stays failed.
* The API no longer serves `/webhooks/github` and no longer holds the webhook secret or GitHub token. Job items and queue messages come from `ush_core.jobs` (`new_job_item`, `scan_message`) in both places.
* Terraform `webhook.tf`: the Lambda, a Lambda target group, permission and a priority 5 listener rule (ALB parts only when `enable_api`). Async retries are off; the fetch reports its own failures.
* Review fixes: the job ID is derived from GitHub's delivery ID, so a replayed or redelivered webhook makes no new job; a fetch only runs while the job is `FETCHING_SOURCE`; repository and commit SHA are validated and malformed payloads get 400; an ALB request can never take the fetch path; stored errors are fixed categories (archive member names come from the PR author). Open: fetches and ALB requests share one function's concurrency, so a burst of PR events could throttle deliveries; split the fetch into its own function if that shows up.

**Not yet verified:** on AWS. A12's check (PR status with the API service stopped) needs A2, A5 and a test repo.

**Next for Rohit:** A13 API and console on ECS.
**Handoff for Allen:** none; the console never called the webhook.

### 2026-10-24, Rohit (with Claude), A10 remote state

#### Done

* Terraform state moves to S3 (D19): `backend "s3"` with `use_lockfile = true` and encryption, bucket passed at init. `required_version` is now 1.11 or newer for S3 lock files.
* `scripts/bootstrap_state.sh` (`make state`) creates `ush-tfstate-<account id>` once per account, versioned, encrypted, public access blocked, outside the main stack. Safe to rerun; tested under macOS bash 3.2 with a stub `aws` for a new and an existing bucket.
* `make init` points Terraform at the bucket and runs before `plan`, `apply` and `destroy`. CI still uses `init -backend=false`.
* Runbook explains the bucket, per account stacks, and `-migrate-state` for anyone who applied with local state.

**Not yet verified:** the acceptance check (a fresh clone sees the same state, a second `plan` waits on the lock) needs Learner Lab credentials.

**Next for Rohit:** `make state` then A2 once credentials are in place. Code wise, A12 webhook Lambda.
**Handoff for Allen:** if you deploy in your own lab account, run `make state` there once first.

### 2026-10-24, Rohit (with Claude), A7 reaper

#### Done

* New `services/reaper/` Lambda on ECS `STOPPED` events and a 5 minute schedule. When a task stops without a report (crash, out of memory, failed start, exit 0 without writing), or a scan overruns its time box, sits in `STARTING`, or its job sits in `FETCHING_SOURCE`, the reaper writes an error envelope to the report key, only if none exists (S3 `IfNoneMatch`). Overrunning tasks are stopped first.
* The processor stays the only writer of scan outcomes. `COMPLETED` and `FAILED` are final (conditional writes), late reports are ignored, and a failed PR scan now sets a failing GitHub status instead of leaving the PR waiting.
* `core/ush_core/jobs.py` holds the state rules (terminal states, job outcome, stop reasons, overdue scans) with plain unit tests. The dispatcher passes `SCAN_TIMEOUT_SECONDS` to each worker from `var.scan_timeout_seconds`.
* Terraform: `reaper.tf` with two EventBridge rules. C1 has the time box rule, the build script packages the reaper.
* Design change from #6: the reaper writes error reports instead of setting `FAILED` itself, and the sweep scans the jobs table with a filter instead of a sparse index (cheap at our size). I will update ARCHITECTURE.md and D16 in #6 to match.

* Review fixes: one bad job or a failing `StopTask` no longer stops the sweep; the sweep writes its report before stopping the task so its reason wins; a STOPPED event without environment is matched by task ARN; job IDs must be UUIDs and scan types `sast` or `pentest` before anything is written; S3 409 conflicts are retried; the processor ignores reports for scan types the job never had, sends the GitHub status even if SNS fails, lets job status catch up on a retry, and keeps error detail out of the public PR status.
* Known and accepted: if the reaper's error report lands first, a late worker report is ignored and its findings are dropped. A processor that read the scan as running can still update findings just before its outcome write loses. Both are rare and end in a consistent FAILED.

**Not yet verified:** on AWS (EventBridge delivery, the STOPPED event carrying the task's environment overrides, `StopTask`, S3 `IfNoneMatch` on the real bucket). The A7 acceptance check needs a deployed stack.

**Next for Rohit:** A10 remote state.
**Handoff for Allen:** workers must honour `SCAN_TIMEOUT_SECONDS` (C1): stop, write an envelope with `error`, exit 0. Without it the reaper still ends the scan, 5 minutes later and with a less useful message. Write the report with `IfNoneMatch="*"` too, so a worker never overwrites the reaper's error report.

### 2026-10-24, Rohit (with Claude), A11 one task per scan

#### Done

* The dispatcher claims each scan with a conditional update from `QUEUED` to `STARTING` (recording `started_at`) and only the delivery that wins calls `RunTask`. A delivery that loses the claim, or finds a fresh `STARTING` scan, leaves it to the owner. A `STARTING` scan older than `RETRY_STARTING_AFTER` (120 s, more than the Lambda timeout and less than the SQS visibility timeout) means the owner died, so `RunTask` is retried with the same `clientToken = "{job_id}:{scan_type}"`. `STARTING` to `RUNNING` is conditional, and an unexpected state is logged as a warning.
* `tests/test_dispatcher.py` (moto DynamoDB, fake ECS): concurrent deliveries call `RunTask` once, a stale read that loses the claim does nothing, a crash between `RunTask` and the update gets the same task back, and a stale retry runs even when new scans must wait for the cap. The new cases failed before the fix. `tests/lambdas.py` loads any `services/*/handler.py` with fake credentials.
* `maximum_concurrency = 2` was already on the event source mapping. Jobs get an empty `started_at` map at creation.
* C4 has the new `STARTING` state. moto 5.2.4 (Apache 2.0) is a new dev dependency.

**Not yet verified:** against real SQS and ECS (needs A2). The `clientToken` retry assumes ECS returns the original task for the same token within its idempotency window; check that during A2 and record the result in D17. Correctness does not depend on it for duplicate deliveries, only for the crash retry.

**Next for Rohit:** A7 reaper, stacked on this branch.
**Handoff for Allen:** the dashboard may now see `STARTING` in `scan_status`; show it like `QUEUED`.

### 2026-10-24, Rohit (with Claude), API key fails closed

#### Done

* `require_api_key` compares `X-API-Key` with `hmac.compare_digest` and fails closed: 503 when no key is configured, 401 for a missing or wrong key. Before this, an unset `API_KEY_PARAM` let every `/api` call through.
* Local runs can set `API_KEY` instead of `API_KEY_PARAM`; compose passes it to the api service as well as the console. SSM wins when both are set.
* `findings.suppress` returns 404 only when the finding does not exist. Other DynamoDB errors are no longer reported as "finding not found".
* New tests: `tests/test_api_auth.py` (key check plus a route table test that every `/api/*` route needs the key, `/health` and the webhook do not) and `tests/test_api_findings.py`. 57 tests pass. `fastapi` is now a dev requirement so CI can import the app.
* CONTRACTS C6 and THREAT_MODEL T1 updated.

**Not yet verified:** against a deployed API (A5).

**Next for Rohit:** A2 once Learner Lab credentials are in place.
**Handoff for Allen:** contract note in C6: with no key configured the API now answers 503, so a local console run needs the same `API_KEY` exported for both containers (compose already passes it). The console hardening items from the PR #2 review are still open.

### 2026-10-24, Rohit (with Claude), review of PR #2

#### Done

* Merged `main` into PR #2 twice to resolve conflicts with #1 and #3. The console decision is now D14, and `push_images.sh` keeps the bash 3.2 safe lookup and adds `web`.
* Python review: the router split is behavior preserving. Routes, methods, status codes, auth dependencies and the OpenAPI schema match the old `main.py`.
* Security review found a high severity bug, now fixed: the `ush-web` container in `infra/terraform/api.tf` used `"$$API_KEY"`, `"$$DASH_PASSWORD"` and `"$$SESSION_SECRET"`. Terraform leaves `$$` alone and bash turns it into its PID, so the console password and session secret would have been guessable and the API key wrong. Now single `$`, and `terraform validate` passes.

**Not yet verified:** the console on a deployed ALB (needs A5).

**Next for Rohit:** A2. Follow ups in `services/`: compare the API key with `hmac.compare_digest` and fail closed when it is missing (`deps.py`); narrow the catch all in `findings.suppress`; add a test that every `/api/*` route requires the API key.
**Handoff for Allen** (console hardening from the review, needed before A5 turns the ALB on):

* `app/login/session/route.ts` sets a Secure cookie whenever `NODE_ENV` is production. Over the HTTP ALB (D5) browsers drop it, so login loops back to `/login`. Make it configurable or follow `x-forwarded-proto`.
* `app/bff/[...path]/route.ts`: allowlist each path segment (for example `^[A-Za-z0-9_-]+$`) and check the final URL still starts with `/api/` on the API origin, so encoded `..` cannot reach `/docs` or `/openapi.json` with the key attached.
* Login has no rate limit. Add a small per IP counter or delay on 401.
* Cheap extras: require JSON content type and a matching `Origin` on BFF POSTs, compare password HMACs instead of returning early on length, bind compose ports to `127.0.0.1`, add a timeout and error handling to the BFF upstream fetch.

### 2026-10-23, Allen

#### Done

* Split the FastAPI app into routers under `services/api/app/routers/`. `store.py` is still the only AWS client.
* Added the Next.js console in `dashboard/` with sign-in, scans, findings, and targets. The browser calls `/bff`; the server adds the API key.
* ALB now defaults to the console on port 3000 and sends `/api/*`, `/webhooks/*`, and `/health` to the API. `scripts/push_images.sh` builds the `web` image. `make secrets` also writes the console password and session secret.
* Agent rules: Console section in `AGENTS.md`, `dashboard/AGENTS.md`, and `.cursor/rules/dashboard.mdc`.

**Not yet verified:** Learner Lab apply, a browser pass against a live API, and the GitHub Actions dashboard job. B4 stays open until the demo flow runs on the deployed API.

**Next for Rohit:** A2 still comes before `enable_api`. When A5 turns the API on, run `make secrets` so `/ush/dashboard_password` and `/ush/session_secret` exist, then `make images` includes `web`.
**Next for Allen:** B1 SAST worker. The console shell is in place for B4.

### 2026-10-22, Rohit (with Claude), onboarding Allen

#### Done

* Agreed workflow: every change goes on a task branch and into `main` only through a reviewed PR with green CI. Written into CLAUDE.md (start and end of session steps) and START_HERE Part 5, so both Claude Code sessions follow it.
* START_HERE Part 4 now tells Allen to accept the repo invite first and to read D12 before B1. Decision count in Part 1 updated to D13.
* Allen's write invite (`all3n2601`) is still pending; he only needs to accept it.

**Not yet verified:** A2, still waiting on Learner Lab credentials.

**Next for Rohit:** Learner Lab credentials, then A2 on a `rohit/a2` branch.
**Next for Allen:** accept the invite, follow START_HERE Part 4, then B1 on an `allen/b1` branch.

### 2026-10-22, Rohit (with Claude), A1 closed, A2 prep

#### Done

* Created the private repo `r7bb/unified-security-hub`, pushed `main`, invited Allen (`all3n2601`) with write access. Allen still has to accept the email invite.
* CI run 39822020068 on `main` is green (test and terraform jobs). A1 ticked.
* `scripts/push_images.sh` used `declare -A`, which fails on the bash 3.2 that ships with macOS (`sast: unbound variable`). Rewrote the lookup as a `case`, and unknown image names now fail before the ECR login. Checked under `/bin/bash` 3.2 with stub `aws` and `docker`: default builds all three, named images build only those, a bad name exits 1.
* Reviewed Terraform for A2: dispatcher sets `assignPublicIp` so Fargate can pull from ECR without a NAT, no IAM resources, `enable_api` defaults to false. Nothing blocking found.
* Added D12 (course `sast/` and `pentest/` scanners replace the Semgrep, Gitleaks and ZAP placeholders) and D13 (private Juice Shop versus the public only target check), both open.

**Not yet verified:** A2 needs Learner Lab credentials, none are configured on this laptop yet.

**Next for Rohit:** start the Learner Lab, paste credentials into `~/.aws/credentials`, then A2 (`make plan`, `make apply` with `enable_api = false`).
**Handoff for Allen:** see D12 before starting B1. The course provided `sast/` and `pentest/` code is the real scanner, so B1 starts by getting that code and adding its parser. D13 affects how Juice Shop is hosted in B2.

### 2026-10-22, Rohit (with Claude), A1

#### Done

* Local setup with Python 3.12.14 in `.venv` (made with `uv venv --python 3.12`, since the system `python3` is 3.11).
* `make test`: 40 passed. Coverage of `core/ush_core` is 91 percent.
* `ruff check core services workers tests`: one unused import in `tests/test_safe_zip.py`, fixed. Now clean.
* `./scripts/build_lambdas.sh`, `terraform fmt -check`, `terraform init -backend=false` and `terraform validate` (Terraform 1.16.4): all pass with no changes needed.
* The API app imports with `services/api/requirements.txt` installed, and its routes match CONTRACTS C6.
* Pyright reports no real bugs. The only errors are missing boto3 stubs, `**dict` in a test fixture, and the `getaddrinfo` sockaddr typing in `targets.py`.
* Added `.coverage` to `.gitignore`.

**Not yet verified:** CI on GitHub. The repo has not been pushed yet, so the A1 box stays open until the Actions run is green.

**Next for Rohit:** push the repo and add Allen (START_HERE Part 3, steps 4 and 5), confirm CI is green and tick A1, then A2 first deploy (needs Learner Lab credentials).
**Next for Allen:** unchanged, B1 locally with Docker once the repo is shared.

### 2026-10-22, Rohit (with Claude)

#### Done

* Created the repo structure and all docs.
* `core/ush_core`: safe zip extraction, webhook HMAC check, fingerprints, Semgrep, Gitleaks and ZAP parsers, SARIF output, lifecycle diff, PR gate, target URL safety, raw envelope. 40 tests passing.
* API (FastAPI): scans with presigned upload, start, status, list; findings list and suppress; target register and token verify; GitHub webhook that fetches the PR zip in the background.
* Dispatcher Lambda with concurrency cap and delayed resend. Processor Lambda with baseline fallback, idempotency guard, SARIF to S3, GitHub status and comment, SNS.
* Terraform for the whole stack using LabRole; EC2 and ALB behind `enable_api`.
* Worker stubs and contracts for Allen.

**Not yet verified:** nothing has run against AWS. Terraform was not validated locally. API code compiles but was not run (FastAPI was not installed in the authoring environment).

**Next for Rohit:** A1, then A2.
**Next for Allen:** read CONTRACTS.md, start B1 locally with Docker. No AWS needed yet.
