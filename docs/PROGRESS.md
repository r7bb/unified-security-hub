# Progress and handoff

Update this file at the end of every work session (human or Claude Code). Newest log entry on top. Check a box only when its acceptance check passes.

## Work split

**Rohit, Track A: platform and pipeline.** Everything a job passes through on its way in and out: Terraform, API, queue, dispatcher, processor, finding lifecycle, PR gate, alerts, monitoring, load test.

**Allen, Track B: scanners and experience.** Everything that finds vulnerabilities or shows them: SAST and Pentest worker images, the Juice Shop target, dashboard UI, detection benchmark, correlation stretch goal.

The two tracks meet only at the contracts in [CONTRACTS.md](CONTRACTS.md). Allen can build and test workers locally with Docker while Rohit brings the pipeline up, then plug in.

## Track A, Rohit

* [x] **A0 Scaffold.** Repo layout, core library, API, dispatcher, processor, Terraform, scripts, CI. *Check: 40 unit and threat tests pass.*
* [ ] **A1 Local verification.** `pip install -r requirements-dev.txt`, `make test`, `ruff check`, `terraform fmt` and `terraform validate`. Fix anything they flag (Terraform was written without a local terraform binary, so expect small fmt fixes). *Check: CI is green on GitHub.*
* [ ] **A2 First deploy, pipeline only** (`enable_api = false`). *Check: bucket, three tables, queue plus DLQ, SNS, ECR repos, ECS cluster, both Lambdas exist in Learner Lab.*
* [ ] **A3 Processor smoke test.** Write `scripts/smoke_processor.py`: create a job item, upload a canned `sast.raw.json` envelope (reuse the Semgrep sample from `tests/test_normalize.py`), then assert findings rows, the SARIF file and job `COMPLETED`. Run it twice: second run must show zero NEW. *Check: script passes against real AWS.*
* [ ] **A4 Fake worker end to end.** A tiny image `workers/fake/` that writes a canned envelope to `REPORT_KEY`. Push as `ush/sast:latest`, enqueue a job, watch dispatcher to Fargate to processor. *Check: job goes QUEUED, RUNNING, COMPLETED in under 60 s from submit to running container.*
* [ ] **A5 API live** (`enable_api = true`). Push the API image, hit `/health` through the ALB, run the dashboard flow with curl: create scan, presigned upload, start, poll. *Check: curl walkthrough recorded in this log.*
* [ ] **A6 GitHub PR gate.** Test repo under `r7bb`, webhook to `/webhooks/github`, token in SSM. *Check: a PR adding a seeded SQL injection gets a failing `ush/sast` status and a summary comment; a clean PR passes.*
* [ ] **A7 Task crash handling** (DECISIONS D7). EventBridge rule on ECS task STOPPED with a non zero exit marks the scan FAILED and alerts. *Check: a worker that exits 1 without writing a report still ends the job as FAILED.*
* [ ] **A8 Monitoring and load.** Alarms on DLQ, queue age, Lambda errors. Burst of 20 scans. *Check: API p95 at most 300 ms, no lost jobs, alert email within 1 min.*
* [ ] **A9 SAST no internet egress** (D4). Private subnets, S3 gateway endpoint, ECR and Logs interface endpoints. *Check: a SAST task cannot reach github.com but still completes.*

## Track B, Allen

* [ ] **B1 SAST worker.** Confirm which scanners the course expects (Semgrep and Gitleaks are placeholders). Pin versions, bake rules into the image (no internet at scan time), keep the non root user and `/scratch` only writes. If you add a tool, add its parser and a test in `core/ush_core/normalize.py`. *Check: `docker run` against a sample zip with `--read-only` writes a valid envelope that `parse_envelope` reads.*
* [ ] **B2 Pentest worker and target.** ZAP scan, time boxed, recheck the target with `validate_target_url` first. Host OWASP Juice Shop (EC2 or a Fargate service) and serve the verification token file. *Check: envelope with a `zap` section that `parse_zap` reads, against Juice Shop only.*
* [ ] **B3 Images in ECR.** `scripts/push_images.sh sast pentest` after Rohit's A2. Run each once with `aws ecs run-task`. *Check: both reach COMPLETED through the real pipeline.*
* [ ] **B4 Dashboard.** Next.js app in `dashboard/` (Tailwind, shadcn, TanStack Query, Zustand for the selected project and branch). Sign-in is an httpOnly cookie; the server calls C6 through `/bff`. Views: submit scan with zip upload, job list, findings with suppress, trends (open highs, mean time to remediate), target register and verify. *Check: whole demo flow in a browser against the deployed API, no curl.*
* [ ] **B5 Benchmark.** A test repo with known seeded vulnerabilities and an expected findings list, plus a Juice Shop run. Script that computes detection rate. *Check: at least 70 percent of seeded issues detected; zero NEW on a rescan of unchanged code.*
* [ ] **B6 Stretch: correlation.** Map Express, Flask and Spring routes to endpoints, match SAST and Pentest by endpoint plus CWE, assign P1 to P3.

## Shared

* [ ] **S1 Threat tests.** One test per STRIDE row (see THREAT_MODEL.md). Done: T1, T2, T5 (zip), T6. Left: T3 repudiation, T5 request flood, T6 container escape checks.
* [ ] **S2 Demo script** for the final presentation, rehearsed end to end.
* [ ] **S3 Final report and slides.**
* [ ] **S4 Cost check** against the 35 USD per month estimate using Learner Lab spend.

## Session log

### 2026-10-23, Allen
**Done**
* Split the FastAPI app into routers under `services/api/app/routers/`. `store.py` is still the only AWS client.
* Added the Next.js console in `dashboard/` with sign-in, scans, findings, and targets. The browser calls `/bff`; the server adds the API key.
* ALB now defaults to the console on port 3000 and sends `/api/*`, `/webhooks/*`, and `/health` to the API. `scripts/push_images.sh` builds the `web` image. `make secrets` also writes the console password and session secret.
* Agent rules: Console section in `AGENTS.md`, `dashboard/AGENTS.md`, and `.cursor/rules/dashboard.mdc`.

**Not yet verified:** Learner Lab apply, a browser pass against a live API, and the GitHub Actions dashboard job. B4 stays open until the demo flow runs on the deployed API.

**Next for Rohit:** A2 still comes before `enable_api`. When A5 turns the API on, run `make secrets` so `/ush/dashboard_password` and `/ush/session_secret` exist, then `make images` includes `web`.
**Next for Allen:** B1 SAST worker. The console shell is in place for B4.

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
