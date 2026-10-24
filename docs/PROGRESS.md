# Progress and handoff

Update this file at the end of every work session (human or Claude Code). Newest log entry on top. Check a box only when its acceptance check passes.

## Work split

**Rohit, Track A: platform and pipeline.** Everything a job passes through on its way in and out: Terraform, API, queue, dispatcher, processor, finding lifecycle, PR gate, alerts, monitoring, load test.

**Allen, Track B: scanners and experience.** Everything that finds vulnerabilities or shows them: SAST and Pentest worker images, the Juice Shop target, dashboard UI, detection benchmark, correlation stretch goal.

The two tracks meet only at the contracts in [CONTRACTS.md](CONTRACTS.md). Allen can build and test workers locally with Docker while Rohit brings the pipeline up, then plug in.

## Order of work

Agreed scope order from the professor's review (details in [ARCHITECTURE.md](ARCHITECTURE.md)):

1. Shared Terraform state and first deploy: A10, A2.
2. Pipeline end to end with a fake worker: A3, A4.
3. Every scan reaches an end state: A11, A7.
4. Real SAST worker and the PR gate: B1, A12, A6.
5. API and console live, with status polling: A13 (replaces A5), B4.
6. Private network and pentest on Juice Shop: A9, B2.
7. Monitoring, tracing, load, benchmark: A8, B5.
8. Stretch: B6, public pentest targets.

## Track A, Rohit

* [x] **A0 Scaffold.** Repo layout, core library, API, dispatcher, processor, Terraform, scripts, CI. *Check: 40 unit and threat tests pass.*
* [x] **A1 Local verification.** `pip install -r requirements-dev.txt`, `make test`, `ruff check`, `terraform fmt` and `terraform validate`. Fix anything they flag (Terraform was written without a local terraform binary, so expect small fmt fixes). *Check: CI is green on GitHub.*
* [ ] **A2 First deploy, pipeline only** (`enable_api = false`). *Check: bucket, three tables, queue plus DLQ, SNS, ECR repos, ECS cluster, both Lambdas exist in Learner Lab.*
* [ ] **A3 Processor smoke test.** Write `scripts/smoke_processor.py`: create a job item, upload a canned `sast.raw.json` envelope (reuse the Semgrep sample from `tests/test_normalize.py`), then assert findings rows, the SARIF file and job `COMPLETED`. Run it twice: second run must show zero NEW. *Check: script passes against real AWS.*
* [ ] **A4 Fake worker end to end.** A tiny image `workers/fake/` that writes a canned envelope to `REPORT_KEY`. Push as `ush/sast:latest`, enqueue a job, watch dispatcher to Fargate to processor. *Check: job goes QUEUED, RUNNING, COMPLETED in under 60 s from submit to running container.*
* [ ] **A5 API live** (`enable_api = true`). Becomes part of A13 if D18 is agreed. Push the API image, hit `/health` through the ALB, run the dashboard flow with curl: create scan, presigned upload, start, poll. *Check: curl walkthrough recorded in this log.*
* [ ] **A6 GitHub PR gate.** Test repo under `r7bb`, webhook to `/webhooks/github`, token in SSM. *Check: a PR adding a seeded SQL injection gets a failing `ush/sast` status and a summary comment; a clean PR passes.*
* [ ] **A7 Reaper** (D7, D16). New `services/reaper/` Lambda on ECS `STOPPED` events and a 5 minute sweep. A task that stops without a report, a scan past its time box, a scan stuck in `STARTING` or a job stuck in `FETCHING_SOURCE` gets an error report (written only if none exists), and the processor fails the scan. Terminal states never change and late reports are ignored. *Check: a worker that exits 1 without a report, a worker that sleeps past its time box, and an image that cannot be pulled all end the job as FAILED with an alert.*
* [ ] **A8 Monitoring, tracing and load** (D21). Job ID in every log line, a `job_id` tag on tasks, `scripts/trace_job.sh`. Alarms on DLQ, queue age, Lambda errors, reaper failures, stuck scans, ALB 5xx. Burst of 20 scans. *Check: API p95 at most 300 ms, no lost jobs, alert email within 1 min.*
* [ ] **A9 Private network** (D15). Our own VPC with public and private subnets in two AZs. Workers and Juice Shop are private, with the S3 gateway endpoint and ECR API, ECR Docker and Logs interface endpoints behind `enable_private_workers`. Security groups: SAST egress to the endpoints only, pentest egress to Juice Shop and the endpoints. Confirm Learner Lab allows interface endpoints. *Check: a SAST task cannot reach github.com but still completes; the endpoints cost nothing once the flag is off.*
* [ ] **A10 Terraform remote state** (D19). `scripts/bootstrap_state.sh` creates `ush-tfstate-{account_id}` (versioned, encrypted, public access blocked). Partial `backend "s3"` with `use_lockfile = true`; `make init` passes the bucket. Runbook updated. Do this before A2. *Check: `make plan` from a fresh clone sees the same state, and a second concurrent `plan` waits on the lock.*
* [ ] **A11 One task per scan** (D17). Dispatcher claims each scan with a conditional update from `QUEUED` to `STARTING` before `RunTask`, passes `clientToken = "{job_id}:{scan_type}"`, and the event source mapping gets `maximum_concurrency = 2`. Unit tests with a fake table and fake ECS. *Check: two deliveries of the same message start one task; a crash between `RunTask` and the update does not start a second.*
* [ ] **A12 Webhook Lambda** (D18). ALB sends `/webhooks/*` to a Lambda that checks the HMAC, downloads the PR zip to S3 under a size limit, and enqueues. The API no longer handles webhooks. *Check: with the API service stopped, a PR still gets its `ush/sast` status.*
* [ ] **A13 API and console on ECS** (D18). One Fargate service with the API (8000) and console (3000) containers in the public subnets, security group open to the ALB only, replacing the EC2 instance and its user data. *Check: stopping the task brings a new one up and `/health` recovers without manual steps.*

## Track B, Allen

* [ ] **B1 SAST worker.** Use the course provided `sast/` scanner (see D12; Semgrep and Gitleaks are placeholders). Pin versions, bake rules into the image (no internet at scan time), keep the non root user and `/scratch` only writes. If you add a tool, add its parser and a test in `core/ush_core/normalize.py`. Time box the scan with `SCAN_TIMEOUT_SECONDS` (D16, default 600) and write an error envelope when it runs out. *Check: `docker run` against a sample zip with `--read-only` writes a valid envelope that `parse_envelope` reads.*
* [ ] **B2 Pentest worker and target.** ZAP scan, time boxed with `SCAN_TIMEOUT_SECONDS` (D16, default 1800), recheck the target with `validate_target_url` first. Host OWASP Juice Shop as a Fargate service in the private subnet (D13, D15) and serve the verification token file. *Check: envelope with a `zap` section that `parse_zap` reads, against Juice Shop only.*
* [ ] **B3 Images in ECR.** `scripts/push_images.sh sast pentest` after Rohit's A2. Run each once with `aws ecs run-task`. *Check: both reach COMPLETED through the real pipeline.*
* [ ] **B4 Dashboard.** Next.js app in `dashboard/` (Tailwind, shadcn, TanStack Query, Zustand for the selected project and branch). Sign-in is an httpOnly cookie; the server calls C6 through `/bff`. Views: submit scan with zip upload, job list, findings with suppress, trends (open highs, mean time to remediate), target register and verify. The job page polls status as in D20 (3 s, then 10 s, then 30 s, paused in a hidden tab, stops at an end state). *Check: whole demo flow in a browser against the deployed API, no curl.*
* [ ] **B5 Benchmark.** A test repo with known seeded vulnerabilities and an expected findings list, plus a Juice Shop run. Script that computes detection rate. *Check: at least 70 percent of seeded issues detected; zero NEW on a rescan of unchanged code.*
* [ ] **B6 Stretch: correlation.** Map Express, Flask and Spring routes to endpoints, match SAST and Pentest by endpoint plus CWE, assign P1 to P3.

## Shared

* [ ] **S1 Threat tests.** One test per STRIDE row (see THREAT_MODEL.md). Done: T1, T2, T5 (zip), T6. Left: T3 repudiation, T5 request flood, T6 container escape checks.
* [ ] **S2 Demo script** for the final presentation, rehearsed end to end.
* [ ] **S3 Final report and slides.** Course deliverables: public UI with a scan button, sample scan report, network diagram, security posture explanation.
* [ ] **S4 Cost check** against the 35 USD per month estimate using Learner Lab spend. Include the endpoint cost of D15 for demo sessions.
* [ ] **S5 Settle the design together.** Allen and Rohit agree on D15 to D21 (or change them), then update slide 3 from the diagram in ARCHITECTURE.md and the README diagram. *Check: both have approved the PR that marks D15 to D21 as agreed.*

## Session log

### 2026-10-24, Rohit (with Claude), professor's review of the proposal
**Done**
* Wrote [ARCHITECTURE.md](ARCHITECTURE.md): answers to each review question, one merged design from both reflections, a slide 3 diagram, endpoint and NAT costs, scope order, division of work, and where the Terraform state lives.
* Proposed decisions D15 to D21 (network, scan end states, one task per scan, API host independence, Terraform state, polling, tracing). D4 is marked as replaced by D15 and D7 as extended by D16.
* Found two real gaps while answering:
  * The dispatcher can start two tasks for one scan. It checks `QUEUED`, starts the task, and only then writes `RUNNING`, with no condition (A11).
  * Nothing moves a crashed, out of memory or hung scan out of `RUNNING` (A7).
* New tasks A10 to A13 and S5, with A7, A8, A9, B1, B2 and B4 updated. Added an order of work above.

**Not yet verified:** design only, nothing built. Prices are approximate `us-east-1` list prices.

**Next for Rohit:** A10 remote state, then A2. A11 needs no AWS and can go first if credentials are still missing.
**Handoff for Allen:** please review ARCHITECTURE.md and D15 to D21 (S5). Where you disagree, say so on the PR. Your side: time boxes in B1 and B2, Juice Shop in the private subnet, and polling in B4.

### 2026-10-24, Rohit (with Claude), API key fails closed
**Done**
* `require_api_key` compares `X-API-Key` with `hmac.compare_digest` and fails closed: 503 when no key is configured, 401 for a missing or wrong key. Before this, an unset `API_KEY_PARAM` let every `/api` call through.
* Local runs can set `API_KEY` instead of `API_KEY_PARAM`; compose passes it to the api service as well as the console. SSM wins when both are set.
* `findings.suppress` returns 404 only when the finding does not exist. Other DynamoDB errors are no longer reported as "finding not found".
* New tests: `tests/test_api_auth.py` (key check plus a route table test that every `/api/*` route needs the key, `/health` and the webhook do not) and `tests/test_api_findings.py`. 57 tests pass. `fastapi` is now a dev requirement so CI can import the app.
* CONTRACTS C6 and THREAT_MODEL T1 updated.

**Not yet verified:** against a deployed API (A5).

**Next for Rohit:** A2 once Learner Lab credentials are in place.
**Handoff for Allen:** contract note in C6: with no key configured the API now answers 503, so a local console run needs the same `API_KEY` exported for both containers (compose already passes it). The console hardening items from the PR #2 review are still open.

### 2026-10-24, Rohit (with Claude), review of PR #2
**Done**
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
**Done**
* Split the FastAPI app into routers under `services/api/app/routers/`. `store.py` is still the only AWS client.
* Added the Next.js console in `dashboard/` with sign-in, scans, findings, and targets. The browser calls `/bff`; the server adds the API key.
* ALB now defaults to the console on port 3000 and sends `/api/*`, `/webhooks/*`, and `/health` to the API. `scripts/push_images.sh` builds the `web` image. `make secrets` also writes the console password and session secret.
* Agent rules: Console section in `AGENTS.md`, `dashboard/AGENTS.md`, and `.cursor/rules/dashboard.mdc`.

**Not yet verified:** Learner Lab apply, a browser pass against a live API, and the GitHub Actions dashboard job. B4 stays open until the demo flow runs on the deployed API.

**Next for Rohit:** A2 still comes before `enable_api`. When A5 turns the API on, run `make secrets` so `/ush/dashboard_password` and `/ush/session_secret` exist, then `make images` includes `web`.
**Next for Allen:** B1 SAST worker. The console shell is in place for B4.

### 2026-10-22, Rohit (with Claude), onboarding Allen
**Done**
* Agreed workflow: every change goes on a task branch and into `main` only through a reviewed PR with green CI. Written into CLAUDE.md (start and end of session steps) and START_HERE Part 5, so both Claude Code sessions follow it.
* START_HERE Part 4 now tells Allen to accept the repo invite first and to read D12 before B1. Decision count in Part 1 updated to D13.
* Allen's write invite (`all3n2601`) is still pending; he only needs to accept it.

**Not yet verified:** A2, still waiting on Learner Lab credentials.

**Next for Rohit:** Learner Lab credentials, then A2 on a `rohit/a2` branch.
**Next for Allen:** accept the invite, follow START_HERE Part 4, then B1 on an `allen/b1` branch.

### 2026-10-22, Rohit (with Claude), A1 closed, A2 prep
**Done**
* Created the private repo `r7bb/unified-security-hub`, pushed `main`, invited Allen (`all3n2601`) with write access. Allen still has to accept the email invite.
* CI run 39822020068 on `main` is green (test and terraform jobs). A1 ticked.
* `scripts/push_images.sh` used `declare -A`, which fails on the bash 3.2 that ships with macOS (`sast: unbound variable`). Rewrote the lookup as a `case`, and unknown image names now fail before the ECR login. Checked under `/bin/bash` 3.2 with stub `aws` and `docker`: default builds all three, named images build only those, a bad name exits 1.
* Reviewed Terraform for A2: dispatcher sets `assignPublicIp` so Fargate can pull from ECR without a NAT, no IAM resources, `enable_api` defaults to false. Nothing blocking found.
* Added D12 (course `sast/` and `pentest/` scanners replace the Semgrep, Gitleaks and ZAP placeholders) and D13 (private Juice Shop versus the public only target check), both open.

**Not yet verified:** A2 needs Learner Lab credentials, none are configured on this laptop yet.

**Next for Rohit:** start the Learner Lab, paste credentials into `~/.aws/credentials`, then A2 (`make plan`, `make apply` with `enable_api = false`).
**Handoff for Allen:** see D12 before starting B1. The course provided `sast/` and `pentest/` code is the real scanner, so B1 starts by getting that code and adding its parser. D13 affects how Juice Shop is hosted in B2.

### 2026-10-22, Rohit (with Claude), A1
**Done**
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
**Done**
* Created the repo structure and all docs.
* `core/ush_core`: safe zip extraction, webhook HMAC check, fingerprints, Semgrep, Gitleaks and ZAP parsers, SARIF output, lifecycle diff, PR gate, target URL safety, raw envelope. 40 tests passing.
* API (FastAPI): scans with presigned upload, start, status, list; findings list and suppress; target register and token verify; GitHub webhook that fetches the PR zip in the background.
* Dispatcher Lambda with concurrency cap and delayed resend. Processor Lambda with baseline fallback, idempotency guard, SARIF to S3, GitHub status and comment, SNS.
* Terraform for the whole stack using LabRole; EC2 and ALB behind `enable_api`.
* Worker stubs and contracts for Allen.

**Not yet verified:** nothing has run against AWS. Terraform was not validated locally. API code compiles but was not run (FastAPI was not installed in the authoring environment).

**Next for Rohit:** A1, then A2.
**Next for Allen:** read CONTRACTS.md, start B1 locally with Docker. No AWS needed yet.
