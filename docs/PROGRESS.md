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

## Next steps (2026-12-03)

The pipeline, the console and both scanners run on AWS. A rebuild from an empty account on 2026-12-03 passed the end-to-end checks (see the top log entry). What is still open:

**Rohit:** A8: the burst p95 is 574 to 877 ms against 300 ms, and one forced CloudWatch alarm email is untested.

**Allen:** B5: the Juice Shop half, which would give an independent detection rate, and a clean-code twin of the seeded app to measure false positives. B6 is a stretch.

**Both:** S2 a timed rehearsal of the browser-led run of show; S3 the report and slides; S4 the cost check against Learner Lab spend; S1 closes when the request-flood part of T5 is accepted. Run `make destroy` when the lab session ends for good; both buckets stay.

## Track A, Rohit

* [x] **A0 Scaffold.** Repo layout, core library, API, dispatcher, processor, Terraform, scripts, CI. *Check: 40 unit and threat tests pass.*
* [x] **A1 Local verification.** `pip install -r requirements-dev.txt`, `make test`, `ruff check`, `terraform fmt` and `terraform validate`. Fix anything they flag (Terraform was written without a local terraform binary, so expect small fmt fixes). *Check: CI is green on GitHub.*
* [x] **A2 First deploy, pipeline only** (`enable_api = false`). *Check: bucket, three tables, queue plus DLQ, SNS, ECR repos, ECS cluster, both Lambdas exist in Learner Lab.*
* [x] **A3 Processor smoke test.** Write `scripts/smoke_processor.py`: create a job item, upload a canned `sast.raw.json` envelope (reuse the Semgrep sample from `tests/test_normalize.py`), then assert findings rows, the SARIF file and job `COMPLETED`. Run it twice: second run must show zero NEW. *Check: script passes against real AWS.*
* [x] **A4 Fake worker end to end.** A tiny image `workers/fake/` that writes a canned envelope to `REPORT_KEY`. Push as `ush/sast:latest`, enqueue a job, watch dispatcher to Fargate to processor. *Check: job goes QUEUED, RUNNING, COMPLETED in under 60 s from submit to running container.*
* [x] **A5 API live** (`enable_api = true`). Becomes part of A13 if D18 is agreed. Push the API image, hit `/health` through the ALB, run the dashboard flow with curl: create scan, presigned upload, start, poll. *Check: curl walkthrough recorded in this log.*
* [x] **A6 GitHub PR gate.** Passed 2026-12-03 on a private test repo under `all3n2601` (`ush-pr-gate-test`; the `r7bb` repo was not needed). Test repo, webhook to `/webhooks/github`, token in SSM. *Check: a PR adding a seeded SQL injection gets a failing `ush/sast` status and a summary comment; a clean PR passes.*
* [x] **A7 Reaper** (D7, D16). New `services/reaper/` Lambda on ECS `STOPPED` events and a 5 minute sweep. A task that stops without a report, a scan past its time box, a scan stuck in `STARTING` or a job stuck in `FETCHING_SOURCE` gets an error report (written only if none exists), and the processor fails the scan. Terminal states never change and late reports are ignored. *Check: a worker that exits 1 without a report, a worker that sleeps past its time box, and an image that cannot be pulled all end the job as FAILED with an alert.*
* [ ] **A8 Monitoring, tracing and load** (D21). Job ID in every log line, a `job_id` tag on tasks, `scripts/trace_job.sh`. Alarms on DLQ, queue age, Lambda errors, reaper failures, stuck scans, ALB 5xx. Burst of 20 scans. *Check: API p95 at most 300 ms, no lost jobs, alert email within 1 min.*
* [x] **A9 Private network** (D15). Our own VPC with public and private subnets in two AZs. Workers and Juice Shop are private, with the S3 gateway endpoint and ECR API, ECR Docker and Logs interface endpoints behind `enable_private_workers`. Security groups: SAST egress to the endpoints only, pentest egress to Juice Shop and the endpoints. Confirm Learner Lab allows interface endpoints. *Check: a SAST task cannot reach github.com but still completes; the endpoints cost nothing once the flag is off.*
* [x] **A10 Terraform remote state** (D19). `scripts/bootstrap_state.sh` creates `ush-tfstate-{account_id}` (versioned, encrypted, public access blocked). Partial `backend "s3"` with `use_lockfile = true`; `make init` passes the bucket. Runbook updated. Do this before A2. *Check: `make plan` from a fresh clone sees the same state, and a second concurrent `plan` waits on the lock.*
* [x] **A11 One task per scan** (D17). Dispatcher claims each scan with a conditional update from `QUEUED` to `STARTING` before `RunTask`, passes `clientToken = "{job_id}:{scan_type}"`, and the event source mapping gets `maximum_concurrency = 2`. Unit tests with a fake table and fake ECS. *Check: two deliveries of the same message start one task; a crash between `RunTask` and the update does not start a second.*
* [x] **A12 Webhook Lambda** (D18). Passed 2026-12-03. ALB sends `/webhooks/*` to a Lambda that checks the HMAC, downloads the PR zip to S3 under a size limit, and enqueues. The API no longer handles webhooks. *Check: with the API service stopped, a PR still gets its `ush/sast` status.*
* [x] **A13 API and console on ECS** (D18). One Fargate service with the API (8000) and console (3000) containers in the public subnets, security group open to the ALB only, replacing the EC2 instance and its user data. *Check: stopping the task brings a new one up and `/health` recovers without manual steps.*

## Track B, Allen

* [x] **B1 SAST worker.** Build the SAST worker using Semgrep and Gitleaks (D12 corrected by Allen; D22). Pin versions, bake rules into the image (no internet at scan time), keep the non root user and `/scratch` only writes. If you add a tool, add its parser and a test in `core/ush_core/normalize.py`. Time box the scan with `SCAN_TIMEOUT_SECONDS` (D16, default 600) and write an error envelope when it runs out. *Check: `docker run` against a sample zip with `--read-only` writes a valid envelope that `parse_envelope` reads.*
* [x] **B2 Pentest worker and target.** Local passive-baseline and owned-target image checks pass; the private ECS deployment passed on AWS on 2026-12-01 and 2026-12-02 (D26: Juice Shop found by task IP). ZAP scan, time boxed with `SCAN_TIMEOUT_SECONDS` (D16, default 1800), recheck the target with `validate_target_url` first. Host OWASP Juice Shop as a Fargate service in the private subnet (D13, D15) and serve the verification token file. *Check: envelope with a `zap` section that `parse_zap` reads, against Juice Shop only.*
* [x] **B3 Images in ECR.** `scripts/push_images.sh sast pentest` after Rohit's A2. Run each once with `aws ecs run-task`. *Check: both reach COMPLETED through the real pipeline.* SAST half passed on AWS 2026-11-20; pentest half passed 2026-12-01 with D26 (Juice Shop by task IP).
* [x] **B4 Dashboard.** Next.js app in `dashboard/` (Tailwind, shadcn, TanStack Query, Zustand for the selected project and branch). Sign-in is an httpOnly cookie; the server calls C6 through `/bff`. Views: submit scan with zip upload, job list, findings with suppress, trends (open highs, mean time to remediate), target register and verify. The job page polls status as in D20 (3 s, then 10 s, then 30 s, paused in a hidden tab, stops at an end state). *Check: whole demo flow in a browser against the deployed API, no curl.* Passed 2026-12-02 (see the log).
* [ ] **B5 Benchmark.** A test repo with known seeded vulnerabilities and an expected findings list, plus a Juice Shop run. Script that computes detection rate. *Check: at least 70 percent of seeded issues detected; zero NEW on a rescan of unchanged code.* SAST half (`benchmark/`): 12 of 21 seeds (57 percent) on 2026-12-01, 21 of 21 after the rule fix on 2026-12-02, but on the seeds the new rules were written against, so not an independent rate; 0 NEW on rescan. Juice Shop half open.
* [ ] **B6 Stretch: correlation.** Map Express, Flask and Spring routes to endpoints, match SAST and Pentest by endpoint plus CWE, assign P1 to P3.

## Shared

* [ ] **S1 Threat tests.** One test per STRIDE row (see THREAT_MODEL.md). Every row has tests now; T5's request flood still needs the A8 load test run on AWS.
* [ ] **S2 Demo script** for the final presentation, rehearsed end to end. [DEMO.md](DEMO.md) has the measured metrics and the run of show; every AWS step ran on 2026-12-03, a timed run with both presenters is still open.
* [ ] **S3 Final report and slides.** Course deliverables: public UI with a scan button, sample scan report, network diagram, security posture explanation. Drafts: network diagram in [ARCHITECTURE.md](ARCHITECTURE.md), posture in [SECURITY_POSTURE.md](SECURITY_POSTURE.md).
* [ ] **S4 Cost check** against the 35 USD per month estimate using Learner Lab spend. Include the endpoint cost of D15 for demo sessions. Estimate in [COST.md](COST.md): about 67 USD a month if left running, about 0.085 USD per session hour with the API on (D25).
* [ ] **S5 Settle the design together.** Allen and Rohit agree on D15 to D21 (or change them), then update slide 3 from the diagram in ARCHITECTURE.md and the README diagram. *Check: both have approved the PR that marks D15 to D21 as agreed.*

## Session log

### 2026-12-03, Allen (with Claude), PR gate on a rebuilt stack, and a webhook 502

#### Done

* Rebuilt the stack again (111 resources) and created the `pull_request` webhook on `all3n2601/ush-pr-gate-test` (hook 720205471) pointing at the new `webhook_url`, with the secret from `/ush/webhook_secret`. The stored GitHub token was still valid.
* PR gate timing with private workers: the first reopen of `seeded-sqli` posted `ush/sast` failure ("1 new high severity finding(s)", linking to this stack) 40 s later (17:45:02Z to 17:45:42Z). Reopening the three PRs again took 44 s (`seeded-sqli`), 50 s (`clean-change`) and 39 s (`api-down-change`), all success, because each branch had already been scanned and the finding was OPEN, not NEW (D2, D3).
* **Bug found and fixed (#51, merged at Allen's request before Rohit's review):** every response from the webhook Lambda reaches the load balancer's caller as a 502. `respond()` in `services/webhook/handler.py` sets `statusDescription` to `"200"`; an ALB Lambda target expects the form `"200 OK"`. GitHub's delivery log showed 502 for the ping, `closed` and `reopened` deliveries, although the Lambda ran (0.1 to 0.8 s) and the scan started, and GitHub does not retry. An unsigned POST, which the Lambda answers 401 itself, also returned 502. After patching a copy of the built zip to `f"{status} {HTTPStatus(status).phrase}"` and deploying it to the temporary Lambda with `update-function-code`, the same POST returned 401 and the deliveries showed 200 and 202. #51 makes that one-line change in `services/webhook/handler.py` with a regression test (it fails without the fix); the existing unit tests call the handler directly, so they could not see this. After `make build` and an apply from that branch the unsigned POST returned 401 and GitHub's deliveries showed 200 and 202. A stack built from a commit before #51 still returns 502 to GitHub.

**Not yet verified:** the SNS alert email on this stack (the subscription for `alert_email` must be confirmed after every rebuild); a failing PR repeated on a branch that has never been scanned after the patch.

**Next for Rohit:** review #51 after the fact (it is in `services/webhook/`, his folder) and the alert email on a stack.

**Next for Allen:** use a never-scanned branch for the live PR segment, and point the webhook at the new URL after each rebuild.

### 2026-12-03, Allen (with Claude), final test on a rebuilt stack

#### Done

* Rebuilt the stack in account 730335322703 from empty state (the 12-01 stack had been destroyed): `make secrets`; base apply with `enable_api=false` (94 resources); `make images` (sast, pentest, api, web); apply with the API on (17 added, 2 changed); `scripts/push_images.sh juice juice-proof`; `scripts/juice_backend.sh -auto-approve`; then registered and verified the facade as a target. `enable_private_workers` and `enable_juice_shop` were on, no NAT gateway.
* Results on AWS:

| Check | Result |
|---|---|
| SAST scan through the API | job RUNNING at 2 s; COMPLETED at 98 s (cold, first scan after the endpoints came up) and 37 s (rescan). 1 NEW with gate failed, then 0 NEW and 1 OPEN with gate passed. Create 80 ms, start 187 ms |
| Pentest on our private Juice Shop | COMPLETED in 136 s, 11 NEW, none HIGH, gate passed. Rescan: 0 NEW, 11 OPEN |
| Seeded benchmark through the deployed API | 21 of 21 seeds detected (score by file, line and CWE), 22 findings, 1 outside the seeded lines (an XSS finding on the seeded eval line). Rescan 0 NEW, 22 OPEN |
| `make smoke` | passed: 1 NEW, then 0 NEW and 1 OPEN |
| `make load` (20 scans), two runs | 20 of 20 completed, none lost; burst p95 877 ms (first burst after the deploy) and 574 ms, against 300 ms, so not met; poll p95 92 and 87 ms |

* Console in a browser against the ALB over HTTP: sign in, upload `demo/sqli-demo.zip` in the file picker, Start scan, the list updated by itself to completed (1 new, gate failed), Findings showed the SQL injection, Suppress with a reason worked, Targets showed the target as verified, and Trends drew the live `bench-aws` scans (22 new with the gate failed, then 22 open with it passed). The only console error is a 404 for `/favicon.ico`.
* Three snags while rebuilding, now in the DEMO.md rebuild notes: `make apply` asks for approval (use `-auto-approve`); verifying right after `juice_backend.sh` fails until ECS has replaced the old facade task; `aws s3 cp` has no `--expected-bucket-owner`, use `aws s3api put-object`.
* Updated for this run: README status row, ARCHITECTURE status (D15 to D21 agreed and built), SECURITY_POSTURE status and gap table (D13 agreed, benchmark not independent), DEMO.md metrics, and the Next steps section here, which still described 2026-11-11.

**Not yet verified:** the GitHub PR gate on this stack (no `/ush/github_token` in SSM and the webhook was not pointed at it; it was measured on 2026-12-03 on the earlier setup, see DEMO.md); a forced CloudWatch alarm email; the SNS alert email on this stack; the Trends hover tooltip; cost against Learner Lab spend (S4); register and verify of the target through the console form (done with curl, the console only showed the result).

**Next for Allen:** a timed rehearsal; decide whether to leave the stack up overnight or `make destroy` (it costs about 0.115 USD an hour with private workers on).

**Next for Rohit:** A8's latency target and the alarm email.

### 2026-12-03, Allen (with Claude), B4 trends view

#### Done

* New Trends page (`/trends`, nav link in the shell): for the selected project and branch it plots the newest 20 finished scans as stacked bars (new or regressed, open) with a gate passed or failed mark under each bar, four summary tiles (finished scans, gate pass rate, new or regressed in the latest scan, fixed across the scans shown), hover and keyboard tooltips, and a table view. It reads `GET /api/scans`, the same request and cache key as the Scans page, so no API or contract change. The chart is dependency-free SVG; its two series colours passed `validate_palette.js` on the white panel.
* `dashboard/lib/trends.ts` holds the pure logic (points, summary, axis). Four new tests in `dashboard/tests/lib.test.mjs`: ordering and filtering, the 20-scan cap, gate rate, and the axis. The shell nav now wraps on a phone.
* `npm run typecheck`, `npm run lint`, `npm run build` and `npm test` (27 passed) are clean. Checked in a browser against a fake local API at desktop and phone width: no console errors.

**Not yet verified:** against the deployed API (the fake API returned the same shape as `GET /api/scans`), and the hover tooltip was not exercised in a browser. The chart's x axis is scan order, not elapsed time. Open highs over time are not plotted because job results carry status counts, not severities; that needs a Track A change to store severity counts per job.

**Next for Allen:** push the `web` image (`scripts/push_images.sh web`) and reapply before the demo, then open Trends against the live stack.

### 2026-12-03, Allen (with Claude), font license text

* Added `dashboard/app/fonts/OFL.txt` (the SIL OFL 1.1 text and the copyright lines for IBM Plex and Bricolage Grotesque, copied from the `google/fonts` repository), the follow-up Rohit asked for on #44. Reviewed and approved #45 (A8 connection pool); A8 stays unticked until `make load` runs against a deployed stack.

### 2026-12-03, Rohit (with Claude), A8 connection pool

#### Done

* Reviewed and merged #44 (Allen's AWS session: B4 in a browser, A6 and A12 passed, A8 measured with D27 at 483 and 478 ms warm). Follow-up for Allen: ship the SIL OFL 1.1 text with the fonts in `dashboard/app/fonts/`.
* The API's S3, DynamoDB and SQS clients now pool 50 connections instead of boto3's default 10 (`store.AWS_MAX_POOL_CONNECTIONS`, `tests/test_api_clients.py`). The API is one uvicorn process; a burst of 20 starts makes about 20 concurrent calls to each service, so with 10 connections half of them waited. That fits #44's numbers: a start takes 97 ms alone and about 500 ms in the burst, while the task's CPU stayed low.

**Not yet verified:** the burst p95 with this change; A8 stays unticked.

**Handoff for Allen:** if your lab is up, `make load URL=http://<alb dns>` after this deploys (`scripts/push_images.sh api`, then force a new deployment of `ush_web`). If p95 is still over 300 ms, the next suspect is the single process itself (more uvicorn workers).

### 2026-12-03, Allen (with Claude), Rohit's A6, A8 and A12 checks on AWS, and the console job page

Allen asked to take Rohit's open checks (AGENTS.md allows it "unless told otherwise"). No open pull requests and no new Rohit branches overlapped. No Track A file was edited; the findings for Rohit are below.

#### Done

* Deployed the stack in Allen's lab account with `enable_api`, an alert email, and no Juice Shop or private-worker endpoints (about 0.085 USD an hour). Created a private repo `all3n2601/ush-pr-gate-test` with a clean `main`, a branch with a seeded SQL injection and a harmless branch, a `pull_request` webhook to the ALB, and a fine-grained token limited to that repo, stored in SSM (`/ush/github_token`, expires in 7 days).
* **A6 passed:** PR #1 (seeded SQL injection) got a failing `ush/sast` status ("1 new high severity finding(s)") and a summary comment 3 min 23 s after opening; PR #2 (harmless) got success after 1 min 10 s.
* **A12 passed:** with the API and console service scaled to 0 tasks (console 503), PR #3 still got `ush/sast` success, 4 min 13 s after opening. All three are inside the 5 minute target, but the spread is wide.
* **A8, load: not met.** `make load` (20 scans, client in Boston): 20 of 20 completed, none lost, burst p95 956 ms on the first burst after a deploy, then 483 and 478 ms warm, against 300 ms. This is the same as before #39 (474 to 543 ms), so the asynchronous start did not change the result. Per call: `create` p95 254 ms, `start` p95 501 ms; alone they take 74 and 97 ms (a health check takes 67 ms from here). The load balancer's `TargetResponseTime` for the burst minutes was about 365 ms at p95. No jump at 10 concurrent requests, so it is not boto3's default pool of 10. The one-minute CPU average peaked at 8 percent, which cannot show a one-second burst, so a single Python process being the limit is still possible. Recorded under D27 and in `docs/DEMO.md`.
* **Defect fixed (console job page):** every details link the processor emits (PR comment, commit status, alert email) is `/scans/<job id>`, and the console had no such route, so they all 404'd after sign-in. `dashboard/app/(console)/scans/[jobId]/page.tsx` and `features/scans/job-screen.tsx` add the job page that D20 describes: it polls the job as in D20, shows counts, gate, errors and report links through the shared `features/scans/job-details.tsx`, and sets the project and branch pickers to the job's. Checked in a browser on the real link from PR #1's comment. `npm run typecheck`, `npm run lint`, `npm run build` and `npm test` (23 of 23) pass.
* The `ush_alb_alb_5xx` alarm went to ALARM at 05:41:12 UTC from a single 503 while the ALB was first starting up. Its threshold is "more than 0 in a minute", so every redeploy can email.

**Not yet verified:**

* A8's alert email within 1 minute: the alarm `ush_StuckScans` was forced at 05:54:58 UTC, but the email's arrival time has not been read, so no time is recorded. A8 stays unticked (the p95 target also fails).
* S1's T5 flood row stays open: the burst completed every scan but missed 300 ms.
* The job page was checked for a completed job; a running job's polling on that page was not watched.

**Handoff for Rohit:** (1) the p95 target is still missed after #39; the load balancer measures about 365 ms at p95 for the burst, so the API needs about 20 percent less time per call, or the target needs a warm-up step and a different measuring point (from inside AWS, not a laptop). Per-call work is about 30 ms of server time, and it grows four to five times at 20 concurrent starts. (2) The first burst after a deploy was 956 ms, so the demo needs a warm-up burst. (3) Consider a less sensitive `ush_alb_alb_5xx` threshold (for example 5 in 5 minutes). (4) The test repo is under `all3n2601`, not `r7bb`; nothing in the code depends on the owner.

**Next for Allen:** read the alarm email time; open the PR for `allen/b4-server-pickers`; delete the test repo and revoke the token after the demo.

### 2026-12-02, Allen (with Claude), B4 browser flow on AWS, B2 and B4 ticked

#### Done

* Deployed the stack in Allen's lab account (730335322703): base apply with `enable_api=false` (93 resources), six images pushed, then the full apply with `enable_private_workers` and `enable_juice_shop`, then `scripts/juice_backend.sh` (Juice Shop at `10.20.11.98:3001`).
* **B4 check passed in a browser against the deployed API:** sign in, upload a zip, start, the job went QUEUED to COMPLETED in under a minute (20 NEW, gate failed on the seeded app), findings page (17 high, 3 medium, filters, stats), suppress one finding, register a target, verify it, pentest scan from the target dropdown (11 NEW, gate passed), and a rescan of the same target (0 NEW, 11 OPEN, gate passed). The one step outside the console is publishing the ownership token to the facade's S3 proof object, which the runbook assigns to the target owner.
* **Bug found by that run and fixed (`dashboard/lib/api/client.ts`):** `POST /bff/scans/{id}/start` and `/targets/{id}/verify` returned 403, because the BFF refuses a POST that is not `application/json` and `hub()` set that header only when a request had a body. #35's mock-API testing could not see it. Every write is now sent as JSON; regression test `hubHeaders` in `dashboard/tests/lib.test.mjs`.
* **Build bug fixed (D28):** the `web` image failed to build because Google Fonts began serving font URLs without a file extension, which Next 15.5.28's `next/font/google` cannot read (a warm local cache hid it). The console now serves the three font families itself (`dashboard/app/fonts/`, 132 KB, SIL OFL), so the build makes no network request for fonts.
* Console dropdowns now come from the API: project and branch from `GET /api/projects`, targets from `GET /api/targets` (Rohit's #38). Browser history is only a fallback if the API is down. `stores/targets.ts` is gone, so TanStack Query holds targets as `dashboard/AGENTS.md` requires. Checked live: the new project appeared in the dropdown after its first scan, and the target dropdown listed only the verified target.
* **B5 pentest half:** answer key `benchmark/pentest_expected.json` written from `curl` on a local copy of Juice Shop and the facade (not from ZAP output), scorer `benchmark/pentest_benchmark.py`, `tests/test_pentest_benchmark.py` (9 tests). On scan 766d70d5: 11 of 12 detected (Juice Shop 7 of 8, facade 4 of 4), no must-not-report rule, rescan edfa18ad 0 NEW and 11 OPEN. The four "Server leaks version" findings come from our own facade (`Server: BaseHTTP/0.6 Python/3.12.16`), not Juice Shop.
* B2 ticked: the private ECS deployment has now run twice (2026-12-01 and today) through the real pipeline, with ZAP findings read by `parse_zap`.
* Cost: this session ran the API (about 0.085 USD an hour), the private-worker endpoints (0.03) and Juice Shop (0.04), roughly 0.155 USD an hour for about two hours.

**Not yet verified:**

* B5 stays unticked. The pentest half is measured (`benchmark/pentest_benchmark.py`: 11 of 12 passive issues, 0 NEW on rescan), but the key was written after the first scan and a passive baseline cannot see SQL injection or XSS, so neither half is an independent rate. Allen decides whether that is enough to tick it.
* Mean time to fix (shows "No fixes yet"): no scan has fixed a finding on this stack.
* The retry-upload path against real S3. The first start failed after the zip uploaded, but the page was reloaded before Retry was used.
* The `web` image was pushed and redeployed twice; the old unverified target `10.20.11.243` stays in the table (the API has no delete).

**Gotcha for the runbook:** `scripts/juice_backend.sh` redeploys the facade, which gets a new IP. Read the facade's IP only after `aws ecs describe-services --cluster ush_targets --services ush_juice_proof` shows one `COMPLETED` deployment; I registered the old IP first and verify failed with "could not fetch the verification file".

**Next for Allen:** decide whether B5 can be ticked; consider dropping the facade's `Server` header (`workers/juice_shop/proxy.py`); open a PR for this branch (`allen/b4-server-pickers`).
**Next for Rohit:** the burst p95 with #39 can be measured on a live stack (A8); A6 and A12 on a real repository.

### 2026-12-02, Rohit (with Claude), B5 follow-ups from Allen's review of #34

#### Done

* `benchmark/sast_benchmark.py` scores a seed only when the finding also carries the seed's CWE. Rerun: still 21 of 21, 0 NEW on rescan; one finding now matches no seed (`ush.javascript.xss` on the `js-eval` line, a real second issue there).
* The Python taint sources in `workers/sast/rules/semgrep.yml` use `request.data` and `flask.request.data` instead of any `.data` attribute; `tests/test_sast_image.py` checks `pickle.loads(msg.data)` on an internal object stays clean.

**Next for Allen:** review this; the rule change is in your file, as your review asked.

### 2026-12-02, Rohit (with Claude), API listings for the console (B4 handoff)

#### Done

* `GET /api/projects` returns each project that has a job with its sorted branches; `GET /api/targets` returns registered targets newest first with `target_id`, `base_url`, `owner`, `verified`, `created_at` and `verified_at`. The store reads only those fields (a DynamoDB projection), so the ownership token is never read, let alone returned.
* Both scan their table with a bound (20 pages of 500 items, a warning when cut short) and are cached for 15 seconds. The API's own writes (a new job, a registered or verified target) clear the cache, so the console sees its own change at once. A job item without a project or branch is skipped instead of failing the listing.
* `tests/test_api_lists.py` (11 tests, moto). `docs/CONTRACTS.md` C6 and `docs/THREAT_MODEL.md` T4 updated. Python and security reviews: nothing blocking; their should-fix items are in this change.

**Not yet verified:** the routes on AWS (the stack is destroyed).

**Handoff for Allen:** the console can fill its project, branch and target pickers from `/bff/projects` and `/bff/targets` instead of this browser's history, which also fixes the stale-target item from the #35 review. Both return plain JSON lists, as in C6.

### 2026-12-02, Rohit (with Claude), A8 asynchronous start (D27)

#### Done

* `POST /api/scans/{id}/start` no longer downloads and checks the zip. It confirms the upload exists with one S3 HEAD and queues the job; the SAST worker's existing archive check fails an unsafe job through the processor (`FAILED`, `errors.sast`, alert). `store.download_to` is gone. D27 records the trade-off; C6 and threat model T2 updated.
* Start now claims the job with a conditional write before sending its message, so two concurrent starts queue it once (the second gets 409) and a failed send gives the job back; before, both could pass the status check and the second could overwrite RUNNING with QUEUED.
* `tests/test_api_start.py`: start never downloads the zip, a missing upload is still a 400, a second start a 409, a start that loses the race sends nothing, a failed send can be retried, other S3 errors still surface. Python and security reviews: nothing blocking or high; their items are in this change.

**Not yet verified:** the burst p95 with this change (`make load` on AWS), so A8 stays unticked.

**Handoff for Allen:** this is the asynchronous start proposed on #31, built so it can be measured; it waits for your review. The console's start call is unchanged (same 200 and `QUEUED`); a hostile zip now shows as a `FAILED` job a few seconds later instead of a 400 from start.

### 2026-12-02, Allen (with Claude), B4 console review follow-ups

#### Done

Rohit's review of #35 (approved, merged) listed follow-ups; all but one are done in `dashboard/`.

* **Polling:** `lib/polling.ts` now keys the D20 schedule on the age of the newest unfinished job (3 s for 30 s, 10 s until 130 s, then 30 s), so a new scan on the same project and branch starts at 3 s again. An `AWAITING_UPLOAD` job older than 15 minutes no longer keeps the list polling.
* **Failed upload:** the S3 status is shown, the job is kept, and Start scan becomes Retry upload against the same job, with a Discard link. Zips over 50 MB (the API default `MAX_UPLOAD_BYTES`) are refused before a job is created.
* Ids are URL-encoded in the verify and start paths; only `https:` report links render; the findings list waits for a branch and clears the previous suppress error when the dialog opens.
* Saved targets carry a note that they live in this browser and may not exist after a redeploy (`GET /api/targets` is still the real fix, Track A).
* `dashboard/README.md` says what `stores/selection.ts` now holds. `tests/lib.test.mjs`: 18 tests pass.

**Not yet verified:** the retry flow and the hydration-warning check in a browser; the whole flow against the deployed API (B4 stays unticked). The 50 MB limit is copied from the API default, so a changed `MAX_UPLOAD_BYTES` needs the constant updated.

**Next for Allen:** run the B4 flow against a redeployed stack. **Next for Rohit:** optional `GET /api/projects` and `GET /api/targets`.

### 2026-12-02, Allen (with Claude), B5 SAST rule fix

#### Done

* Handoff from Rohit's entry below, done. `workers/sast/rules/semgrep.yml` grows from nine to 16 rules. The Python SQL and command injection taint sources now include `$REQ.form[$KEY]`, `$REQ.json[$KEY]` and `$REQ.data`. New rules: `ush.python.unsafe-pickle`, `ush.python.weak-hash`, `ush.python.path-traversal`, `ush.python.ssrf`, `ush.javascript.xss`, `ush.javascript.open-redirect`, `ush.java.command-injection`. Messages stay static (no `$` in them).
* Rebuilt `ush-sast:bench` (the build runs `semgrep scan --validate` on the pack) and reran `benchmark/sast_benchmark.py`: **21 of 21 detected, 100 percent** on the seeds the rules were written against (not an independent rate). 0 findings outside the seeded lines, 0 NEW on rescan. `benchmark/results.json` and `benchmark/README.md` updated; `expected.json` keeps its pre-fix `in_rule_scope` flags on purpose.
* `USH_SAST_IMAGE=ush-sast:bench pytest tests/test_sast_image.py`: 6 passed, including the safe-code case.
* Review fixes (Rohit, #36): the five safe patterns he listed (own pickle file, MD5 ETag with `usedforsecurity=False`, `secure_filename` path, JSON `res.send`, mapped redirect) raised findings under the first version of the rules. Pickle is now taint mode, weak-hash skips `usedforsecurity=False`, path traversal sanitizes `secure_filename` and `os.path.basename`, XSS sanitizes `Number`, `parseInt`, `parseFloat` and skips object bodies, open redirect skips lookups in a fixed map. Added `get_data`, `get_json`, `req.query[...]`, `redirect(status, url)`, `requests.get(url=...)` and `ProcessBuilder`. The safe-code case in `tests/test_sast_image.py` now holds those samples. Vulnerable variants of each class still fire; the repo's own code gives 0 findings. Not done: a YAML anchor for the shared sources (Semgrep rejects aliases), the containment-check form of path sanitizing (only `secure_filename` and `basename` clear taint), `request.stream` as a source.
* Benchmark rate is now described as "on the seeds the rules were written against", not an independent rate.

**Not yet verified:**

* The new rules were written with the seeded app in view, so 100 percent shows they fire on the patterns they target, not how they generalize. False positives are measured only by five safe patterns in the image test and a scan of this repo. The Juice Shop half of B5 is still open and would give an independent number. B5 stays unticked.
* Full local `pytest -q` could not run: the `.venv` is Python 3.15 and `pydantic-core` will not build, so `tests/test_api_*.py` fail to collect. Everything else ran: 303 passed, 9 skipped, 2 failed in `tests/test_load_test.py` and 1 error in `tests/test_webhook_lambda.py`. Those files are Track A and untouched here; I did not check whether they fail on `main` under Python 3.12. CI is the check.

**Next for Allen:** Juice Shop half of B5 (needs a deployed stack); a clean-code twin of the seeded app to measure false positives.

**Next for Rohit:** review this PR; it is stacked on #34, so merge #34 first.

### 2026-12-02, Rohit (with Claude), plan for the rest of the work

#### Done

* Stack in Rohit's account destroyed and checked: Terraform state is empty, and no ECS cluster, Lambda, queue, table, VPC, endpoint, public IP, load balancer, ECR repo, SNS topic or alarm is left. Only the `ush-tfstate-*` and `ush-artifacts-*` buckets remain, as intended (the bootstrap script creates them).
* Milestone 2 slides and demo script are outside the repo. The demo is recorded from Allen's lab and needs `allen/a14-no-cloud-map`.
* No box ticked this session. A6, A8, A12, B2 to B5 and S1 to S5 stay open.

**Not yet verified:** a forced CloudWatch alarm email; the B4 browser flow; the B5 Juice Shop half; A6 and A12 on a real repo.

**Next for Allen, in order:**

1. Review #34. Rohit built the SAST half of B5, so it needs your review and your agreement to the handoff; an author cannot approve their own PR.
2. B5 rule fix, now #36 (changes requested: false positives that fail the gate, and the rate wording). The original plan, in `workers/sast/rules/semgrep.yml`: add `$REQ.form[$KEY]` as a taint source in `ush.python.command-injection` and `ush.python.sql-injection` (the two in-scope misses), and one general rule for an uncovered class such as weak hash or pickle. Mark that seed `in_rule_scope: true` in `benchmark/expected.json` and record the before and after numbers in `benchmark/README.md`, so the change in scope is visible. Rerun `python benchmark/sast_benchmark.py`; expected 15 of 21 (71 percent). Rohit reviews.
3. Open a PR for `allen/a14-no-cloud-map` (workaround and D26). Before review, make `juice_backend.sh` keep the other flags: it applies with only `-var juice_shop_backend`, so flags passed with `-var` and not in `terraform.tfvars` (such as `enable_api`) are turned off. Update the stale `juice-shop.ush.internal` comments. Rohit reviews.
4. B4 console polish merged as #35 (follow-ups in Rohit's review there). Run B4's check in the browser against the deployed API: sign in, upload, start, watch it complete, suppress, register and verify a target.
5. Log the 12-01 AWS pentest run (11 findings, rescan 0 NEW) and tick B2 and B3 if their checks passed.
6. B5 Juice Shop half: a seeded detection rate for the pentest side and a rescan with 0 NEW.
7. Housekeeping: merge main into any local demo branch that is behind, and install `moto` in your `.venv` so `make test` runs.

**Next for Rohit, in order:**

1. Reviewed #35 (approved, merged) and #36 (changes requested). Review #36 again after its fixes, and the A14 PR when it opens.
2. A6 and A12 together: a test repo under `r7bb` with the webhook and token. A PR with a seeded SQL injection gets a failing `ush/sast` status and a comment, a clean PR passes, and with the API service stopped the PR still gets its status.
3. A8: force a CloudWatch alarm with `aws cloudwatch set-alarm-state` and time its email (the scan alert email is already verified). The p95 target (543 ms against 300) waits on Allen's answer to the asynchronous start proposal on #31; S1's T5 row stays open until it is met.
4. Optional: `GET /api/projects` and `GET /api/targets`.

**Shared:** one Learner Lab session if time allows (Rohit: A6, A12, alarm test; Allen: B4 browser flow, B5 Juice Shop half), then `make destroy`. S3 final report and slides, starting from the Milestone 2 deck; the sample scan report and slide 3 are still missing. S5: tick it and update slide 3 and the README diagram from D15 to D21. S2: rehearse and fill the measured metrics in `docs/DEMO.md`. S4: actual Learner Lab spend in `docs/COST.md`. Anything not met by the deadline goes in the report as not met, with its numbers.

### 2026-12-02, Allen (with Claude), B4 console polish

#### Done

* Restyled the console (sidebar with icons, sticky project and branch bar, panels, status and severity badges, split-screen sign-in) and made it easier to use. All of it is in `dashboard/`; no API call, route or session code changed.
* Project and branch are dropdowns that still accept typing. They suggest the projects and branches that last returned data (kept in `localStorage`), plus `main`, `master` and `develop`. Your name is entered once and reused by the scan, suppress and target forms.
* Scans: drag-and-drop zip box that refuses non-zip files, a target dropdown filled from verified targets, and expandable jobs showing counts, gate result and report links. The job list polls as in D20 (3 s, 10 s, 30 s, stops at an end state, paused in a hidden tab).
* Findings: search, severity and scanner filters beside the status filter, most severe first, a severity bar, CSV export (cells that start like formulas are marked as text), and suppress reasons as a dropdown.
* Targets: this browser remembers the targets it registered (ids and URLs only, never the token) and each row has its own Verify button.
* Tests: `tests/lib.test.mjs` covers the CSV escaping and the polling schedule. `npm run typecheck`, `npm run lint`, `npm run build` and `npm test` (15 of 15) pass. Checked in a browser against a mock API only.

**Not yet verified:** the console against the deployed API (B4's acceptance check), so B4 stays unticked.

**Handoff for Rohit** (API, not blocking): the console cannot list projects, branches or targets because the API has no endpoint for them. `GET /api/projects` (projects and branches with a scan) and `GET /api/targets` (id, base URL, owner, verified) would let the dropdowns come from the server instead of this browser's history. Also `GET /api/scans/{job_id}` is not used by the console yet.

**Next for Allen:** run the whole demo flow in the browser once the stack is up (B4), then B5's rule fix.

### 2026-12-01, Rohit (with Claude), B5 SAST benchmark (crossover, approved by Rohit) and the alert email

#### Done

* **Alert email (A8):** `alert_email` set to Rohit's address, pipeline-only apply by Rohit, subscription confirmed. `scripts/enqueue_scan.py --project alert-check-m2` (job `6b43e0b5-0681-4793-97b3-8e51ecc5157f`): RUNNING at 4.1 s, COMPLETED at 22:38:16.8 UTC with 1 NEW and the gate failed; the processor published to SNS by 22:38:17 (run 367 ms); the email arrived at 22:38 UTC, the same minute, so at most 43 s against the 1 minute target. A forced CloudWatch alarm is not tested yet.
* B5 is Allen's task; Rohit asked for the SAST half before Milestone 2. New `benchmark/seeded_app/` (21 seeded issues in Python, JavaScript, Java and a settings file), `benchmark/expected.json` (answer key), `benchmark/sast_benchmark.py` and `tests/test_benchmark.py` (9 tests, no Docker). Seven seeds are common issues outside the bundled rules' scope, so the rate is not circular. The two hardcoded credentials are synthetic values rendered at run time; nothing secret-shaped is committed.
* Result with the real image (local arm64 build of `workers/sast/Dockerfile`, Semgrep 1.183.0, Gitleaks 8.30.1), twice with the same outcome: **12 of 21 detected, 57 percent, against the 70 percent target.** In the rules' scope 12 of 14 (86 percent); outside it 0 of 7. Rescan of unchanged code: 0 NEW. No finding outside the seeded lines. `benchmark/results.json` has the per-seed detail.

**Not yet verified:** the benchmark through the deployed API (it runs the image locally), and B5's Juice Shop half. B5 stays unticked.

**Next for Rohit:** force a CloudWatch alarm (`aws cloudwatch set-alarm-state`) and confirm its email; A8's latency target stays open.

**Handoff for Allen:** both in-scope misses are a taint-source gap in `workers/sast/rules/semgrep.yml`: `ush.python.command-injection` and `ush.python.sql-injection` list `$REQ.form.get(...)` but not `$REQ.form[$KEY]` (nor `$REQ.data`, `$REQ.json[...]`). Reaching 70 percent also needs rules for classes the pack does not cover yet; even with every in-scope seed found the rate is 14 of 21 (67 percent). Rerun `python benchmark/sast_benchmark.py` after a rule change.

### 2026-12-01, Allen (with Claude), B2 and B3 on AWS without Cloud Map

#### Done

* Deployed the whole stack in Allen's own lab account (730335322703): `make state`, `make secrets`, `terraform apply` with `enable_api`, `enable_private_workers` and `enable_juice_shop` (105 resources), then pushed the six images. Destroyed afterwards (the first destroy timed out on the interface endpoints; the second finished).
* **Learner Lab denies Cloud Map** (`servicediscovery:CreatePrivateDnsNamespace`), so #25's Juice Shop could not be created. D26 replaces the name with Juice Shop's task IP: `juice_shop_backend` variable and `scripts/juice_backend.sh`. This touches Track A files (`infra/terraform/`, `scripts/`); Rohit, please review.
* Ran on AWS: a SAST scan through the API (QUEUED, RUNNING at 3 s, COMPLETED at 37 s and 96 s on two runs, gate failed on the seeded SQL injection); registered the facade's private IP through `/api/targets`, wrote the proof, `verify` returned `verified: true`; a pentest scan completed in about 150 s with 11 NEW findings (5 MEDIUM, 5 LOW, 1 INFO), gate passed.
* Burst of 20 scans (`make load`): 20 of 20 COMPLETED, none lost, p95 543 ms against the 300 ms limit (fail, A8 stays open).
* **Cost:** the session ran with the API (about 0.085 USD an hour, D25), the private-worker endpoints (about 0.03 USD an hour) and Juice Shop (about 0.04 USD an hour, with no Cloud Map charge now).

**Not yet verified:** the GitHub PR gate and webhook (A6, A12), the console in a browser (B4), a crashed or hung worker on AWS (A7), the alert email (A8), and that a SAST task cannot reach github.com (A9). Gitleaks found nothing in my fake keys.

**Next for Allen:** answer Rohit's asynchronous start proposal on #31 (the 300 ms target); B4 against the live API.
**Next for Rohit:** review the Cloud Map change; A6 and A12 on AWS.

### 2026-11-22, Allen (with Claude), review of Rohit's open PRs and #24 sync

#### Done

* Reviewed all open PRs. Merged #33 (B3 SAST on AWS) and #22 (D13, agreed: the allowlist in `core/ush_core/targets.py` is strict and #24's worker uses it). Approved #29 (D15 to D21 agreed), #30 and #32; they conflicted with main in this file, so main was merged into each of their branches (both log entries kept) and all three are merged.
* Held #31 (stale duplicate `### Done` block in its session log; the asynchronous start proposal is still open for Allen) and asked for changes on #25 (`aws_s3_bucket.artifacts` no longer exists after #26; use `data.aws_s3_bucket.artifacts`).
* Merged main into this branch (#22, #26, #27, #28, #33). Conflicts kept both sides in `.env.example`, `workers/pentest/Dockerfile` (this branch's version, which has the `VOLUME` line), `docs/DECISIONS.md` and this file. D13 is now marked agreed.

**Not yet verified:** B2 and B3 on AWS (the pentest image and the Juice Shop target have not run there).

**Next for Allen:** answer Rohit's asynchronous start proposal on #31; then B3's pentest half once #25 lands.
**Next for Rohit:** fix #31 and #25 as commented.

### 2026-11-20, Rohit (with Claude), B3 SAST image on AWS

#### Done

* After #28 merged, `scripts/push_images.sh sast` built `ush/sast:latest` from `main` (`sha256:05031802…`), replacing the A2 test image. The image runs as UID 10001 and declares `/scratch` as a volume.
* `python scripts/enqueue_scan.py --expect COMPLETED` (job `d1414750-c8f2-47dd-b224-6a6e396c057c`): STARTING at 6.3 s, RUNNING at 8.4 s, COMPLETED at 39.9 s, one task, 1 NEW finding. B3's SAST half passes.
* The lab had restarted; the stack was intact and the dispatcher's queue trigger was `Enabled`.

**Not yet verified:** B3's pentest half, so B3 stays unticked. The API service (1 vCPU, 2 GB) and its ALB are on, about 0.085 USD an hour, until an apply without `enable_api`.

**Next for Rohit:** merge order for #29 to #32 once Allen reviews; then A8 `make load` on 1 vCPU.

**Handoff for Allen:** add the `VOLUME ["/scratch"]` line to the pentest Dockerfile on #24 (merge main in first), then B3's pentest half with `scripts/push_images.sh pentest`.

### 2026-11-19, Rohit (with Claude), lab restart

#### Done

* After the lab restart the stack was intact, but the SQS event source mapping for the dispatcher was `Disabled` (`USER_INITIATED`), so no scan would start. A plain apply re-enabled it and applied #27's upload origins (`POST` from `http://localhost:3000` only until the ALB exists). Runbook has a new "After a lab restart" section.
* `make smoke` passed, and a real SAST scan with the `/scratch` volume image completed in 53 s with one task.

**Not yet verified:** A13, A5, A8, A12 and A6, which need the API on.

**Next for Rohit:** apply with `-var enable_api=true`, then the A13 checks.

### 2026-11-19, Rohit (with Claude), S5 design status and PR reviews

#### Done

* S5: D15 to D21 marked agreed in DECISIONS, with what has already run on AWS for each and what is still open. S5's check is Allen approving this pull request.
* Reviewed and approved #28 (B1 `/scratch` volume). It conflicts with main only in this file; Allen merges main in.
* #24's new `VOLUME` commit reviewed; approval stands.
* #22 (D13) out of draft with main merged in (266 passed); #25 brought up to date with #24 (296 passed). Both wait on Allen's review.
* `main` was rewritten on GitHub to drop the AI co-author trailers. Every commit's tree is unchanged, so no content was lost; new commits leave the trailer out.

**Not yet verified:** nothing new on AWS; the lab is stopped.

**Next for Rohit:** next lab session: A13 apply (`enable_api = true`), then A13, A5 and A8 checks; push the SAST image after #28 merges (B3).

**Handoff for Allen:** approve this PR if you agree with D15 to D21; merge main into #28; review #22, then #25.

### 2026-11-20, Rohit (with Claude), queued scans always end (D16)

#### Done

* Found during the A8 load test on AWS: with 55 scans waiting, the dispatcher re-sent each one after 30 s times its attempt number, so when a slot freed up every message was still delayed. It launched 60 scans in 30 minutes against a cap of 4, about half the possible rate. After 20 deferrals a message would go to the dead letter queue, and the reaper never looked at `QUEUED` scans, so that job would have stayed `QUEUED` forever (D16).
* Dispatcher: a waiting scan is re-sent after 30 s plus up to 15 s of jitter. It never claims a scan whose job was queued more than an hour ago (the job's `updated_at`, the reaper's clock), instead of giving up after 20 tries.
* Reaper: a scan of a `QUEUED` or `RUNNING` job that is still `QUEUED` 75 minutes after the job was queued gets an error report, and the processor fails it. `AWAITING_UPLOAD` jobs are left alone.
* Regression tests for both. `core/ush_core/jobs.py` changed, so both of us review.

**Not yet verified:** on AWS. After merge, `make build` and apply, then a burst larger than the cap should drain at close to 4 scans a minute.

**Next for Rohit:** apply after merge and rerun `make load`.

**Handoff for Allen:** review, since `core/` is shared. No contract changes.

### 2026-11-20, Rohit (with Claude), A8 API size (D25) and load test on 1 vCPU

#### Done

* **Fixed hourly cost added, approved by Rohit:** the API service default goes from 0.5 vCPU and 1 GB to 1 vCPU and 2 GB (D25). About 0.025 USD an hour more while `enable_api` is on, nothing while it is off. Session rate with the API on is about 0.085 USD an hour; left running all month about 67 USD. COST.md, the runbook and S4 updated.
* **A8 `make load` on 1 vCPU,** two runs of 20 scans each against the ALB, with the real SAST image:

| | Run 1 | Run 2 | Target |
|---|---|---|---|
| Burst p95 (20 creates and 20 starts) | 474 ms | 521 ms | 300 ms |
| Poll p95 (reported only) | 133 ms | 127 ms | |
| Scans | 20 COMPLETED, none lost | 20 COMPLETED, none lost | 95 percent, none lost |

* 1 vCPU roughly halves the burst latency (start alone was 1 to 1.2 s on 0.5 vCPU) but does not meet 300 ms. The pipeline side of A8 passes: 40 of 40 scans completed and none were lost. D25 and COST.md say so.

**Not yet verified:** A8's latency target (failed on 1 vCPU), so A8 stays unticked. Alert email still unverified (no `alert_email`). The API service and ALB are on until an apply without `enable_api`.

**Next for Rohit:** if Allen agrees to the asynchronous start below, build it as its own A8 change, rerun `make load`, and then decide whether the API can go back to 0.5 vCPU.

**Handoff for Allen: proposal for an asynchronous start (needs your agreement, API contract change).** Today `POST /api/scans/{id}/start` downloads the whole zip and runs `validate_zip` before it queues the job, so 20 starts at once queue on the API's CPU. The SAST worker already downloads the zip again and rejects an unsafe archive with `safe_extract_or_clean`, which ends the scan FAILED with "Source archive failed safety validation". The proposal:

* start keeps its 404 (unknown job), 409 (not `AWAITING_UPLOAD`) and 400 for a missing upload, using one `head_object` instead of a download;
* it then queues the job and returns 200 with `QUEUED`, without downloading or validating the zip;
* a hostile or invalid zip no longer gets a 400 from start. The job goes QUEUED, then FAILED, with the worker's error in `errors.sast`, which the job page already polls (D20);
* the safety check is unchanged in strength: no submitted code is extracted anywhere except the worker's `/scratch`, and `safe_zip.py` stays as strict.

What changes for the console: the upload form can no longer show "rejected archive" straight away; the job page shows the failure a few seconds later. `docs/CONTRACTS.md` C6 and the start tests would change in the same PR. Tell us whether the console can live with that, or whether you'd rather keep the synchronous check and accept the latency.

### 2026-11-19, Rohit (with Claude), A13, A5 and A8 on AWS

#### Done

* **A13:** with `enable_api = true` (applied by Rohit), through the ALB: `/health` 200 in 83 ms, `/` redirects to `/login`, `/login` and `/healthz` 200, `/api` without the key 401. Stopping the task: `/health` returned 503 after 33 s, ECS started a replacement at 30 s, and `/health` was 200 again at 64 s with no manual step.
* **A5:** curl walkthrough: create 201 (0.11 s), presigned upload to S3 204, start 200 (0.25 s), then QUEUED, RUNNING, COMPLETED with 1 NEW finding.
* **Upload origins (#27):** an S3 preflight for `POST` from the console's origin and from `http://localhost:3000` returns 200; from any other origin 403; `GET` 403.
* **A8 load test, three runs:** 60 of 60 scans COMPLETED, none lost; polling p95 128 to 136 ms. The burst p95 was 1.5 s, against a 300 ms target. The ALB's own `TargetResponseTime` agrees (p95 1.2 to 1.4 s in the burst minutes, about 6 ms otherwise), so the time is spent in the API, not on the network.
* **Diagnosis:** timed apart, 20 creates had p95 399 ms but 20 starts 1.6 s. Start made a HEAD, then `download_file` with its transfer thread pool. Locally that is about 20 ms of CPU per start, and on the task's half vCPU 20 of them queue behind each other. The per-minute CPU metric (3 percent) hides a 1.5 s spike.
* **Change in this PR:** start downloads the zip with one streamed `get_object` and no HEAD. Measured on AWS with this image: start p95 0.98 and 1.23 s on two warm bursts (from 1.63 s), create p95 about 290 ms. It also fixes a bug: any S3 error at start (access denied, throttling) used to be reported as "source.zip has not been uploaded yet"; now only a missing object is a 400. New tests cover start.
* **Dispatcher cap is soft:** with SQS `maximum_concurrency = 2`, two dispatcher invocations can both see 3 running tasks and both launch, so 5 scans ran at once against a cap of 4. Deferred scans wait 30 s times the attempt number, so the last ones in a burst can sit a few minutes after capacity frees up.

**Not yet verified:** A8's latency target is not met. Two ways to meet it: 1 vCPU and 2 GB for the API service (about 0.025 USD an hour more while it is on; needs Rohit's yes), or a start that returns at once and leaves the zip check to the worker, which already repeats it (an API contract change; needs Allen). Alert email still unverified (no `alert_email`). `ush/api:latest` in ECR is this branch's build until it merges.

**Next for Rohit:** pick one of the two ways, then rerun `make load`.

**Handoff for Allen:** the start endpoint's responses are unchanged (200, 400 for a missing or rejected zip, 404, 409); a storage outage is now a 500 instead of a misleading 400.

### 2026-11-19, Allen (with Claude), B1 scratch volume fix

#### Done

* Rohit's A2 run (PR #26) showed the B1 image fails on Fargate with `PermissionError`: Fargate creates the `/scratch` bind mount as root with mode 0755 and copies the image directory's owner only when the Dockerfile declares `VOLUME`. `workers/sast/Dockerfile` now declares `VOLUME ["/scratch"]` after the `chown`; the pentest stub on main gets the same line.
* Regression test in `tests/test_threat_posture.py`: any worker Dockerfile that creates `/scratch` must chown it and declare it a volume afterwards. It failed for `sast` and `pentest` before the fix.
* Python: 216 passed, 7 skipped; Ruff clean. The SAST image builds, declares the volume, and writes to `/scratch` as UID 10001 under `docker run --read-only --network none`.

**Not yet verified:** on Fargate. Rohit proved the same one-line change with a test image (real SAST scan COMPLETED in 42 s); push this image with `scripts/push_images.sh sast` after merge.

**Next for Rohit:** review this PR; push the sast image and rerun `scripts/enqueue_scan.py` against it (B3).
**Next for Allen:** add the same `VOLUME` line to the pentest Dockerfile on PR #24 (merge main into that branch first).

### 2026-11-11, Rohit (with Claude), A13 upload origins

#### Done

* The artifacts bucket allowed browser `GET` and `POST` from any origin (`*`), with a TODO to tighten it once the ALB existed. Now it allows only `POST` (the console's presigned upload) from the console behind the ALB and from `upload_origins` (default `http://localhost:3000` for local compose). The rule is left out when there is no origin. Posture test added.
* Plan on the live stack: one in-place update of the CORS rule.

**Not yet verified:** not applied (the agent's applies are blocked by the permission classifier). An upload from the console through the ALB is part of A13's check.

**Next for Rohit:** apply with the rest of A13 once `make secrets` has run.

### 2026-11-11, Rohit (with Claude), A2 first deploy and the AWS pipeline checks

#### Done

* **A2:** the first apply failed: Learner Lab denies `s3:GetBucketObjectLockConfiguration`, which `aws_s3_bucket` always reads. D24: `make state` now also creates `ush-artifacts-<account>`; Terraform reads it as a data source and keeps its settings. `make init` runs `make state`, so a fresh account or a restarted lab works without extra steps. Removed the failed bucket from state and deleted the empty orphan `ush-artifacts-21ee2b`. Apply then added the remaining 17 resources. Bucket, three tables, queue and DLQ, SNS topic, four ECR repos, `ush_scans` cluster and four Lambdas exist.
* **A3:** `make smoke` passed: first run 1 NEW, second run 0 NEW and 1 OPEN.
* **A4:** new `scripts/enqueue_scan.py` queues a scan the way the API does and watches it. Fake worker: RUNNING after 2.1 s, COMPLETED after 20.7 s, so the container ran well within 60 s of submit.
* **A7:** all three end FAILED with the right reason. Crash: "task stopped (EssentialContainerExited, exit code 1) ... no report was written" after 48 s. Hang, time box 60 s for the test: reaper stopped the task (exit 143) and failed the scan after 394 s. Bad image tag: "CannotPullContainerError ... not found" after 105 s. The alert topic published 6 messages (3 new high findings, 3 failed jobs); `ush_ReaperFailures` went to ALARM. Time box and image tag are back to their defaults.
* **A11 on AWS:** two deliveries of one message started one task; the dispatcher logged "was claimed by another delivery".
* **A10:** a second `plan` during the first stopped with "Error acquiring the state lock", and a fresh worktree of this branch (no `.terraform`), after `make init`, planned "No changes" against the shared state.
* **Real SAST on AWS:** the B1 image failed with `PermissionError`: Fargate creates the `/scratch` bind mount as root 0755 and copies the image directory's owner only when the Dockerfile has a matching `VOLUME` line ([ECS bind mounts](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/bind-mounts.html)). Local runs used tmpfs, so they never hit it. Pushed a test image that adds only `VOLUME ["/scratch"]` on top of B1's: the scan completed in 42 s with 1 NEW finding and one task for two deliveries. The repository Dockerfile is Allen's; handoff below.
* **A9:** with `enable_private_workers = true`, Learner Lab created the ECR API, ECR Docker and Logs interface endpoints. The real SAST image completed from the private subnet: no public IP, and the `ush_private` route table holds only the local route and the S3 gateway endpoint, so there is no path to github.com or anywhere else. The first scan pulled its image in 111 s (cold endpoints, 141 s to container start); the second pulled in 14 s (38 s to container start). Applied without the flag afterwards: only the free S3 gateway endpoint is left.
* `make secrets` ran with Rohit's approval (no GitHub token yet).
* Measured for DEMO.md: submit to container start 17 to 20 s with the fake worker and 22 to 30 s with the real SAST image (7 scans, ECS `startedAt` minus job `created_at`); image pull 4 to 9 s. Cost Explorer showed 0.004 USD for November so far, but it lags about a day, so this session is not in it yet; check S4 tomorrow.
* Cost: nothing with an hourly charge is running (no NAT, ALB, interface endpoints or API service). The three `t2.micro` instances in the default VPC are the course's own (`Student-Dev-Server`, `cs6620-t3e1-*`), not ours.

**Not yet verified:** alert email delivery (no `alert_email` subscribed); A9, A13, A5, A12, A6 and A8. The agent's `make secrets` (SSM write), a private worker apply and a fresh clone plan were denied by the permission classifier, so they are left for Rohit to run. `ush/sast:latest` in ECR is the test image until Allen's Dockerfile fix is pushed.

**Next for Rohit:** `make secrets`, `alert_email`, then A9 and A13 in short sessions.

**Handoff for Allen:** add `VOLUME ["/scratch"]` after the `chown` in `workers/sast/Dockerfile` (and the pentest Dockerfile on #24), push with `scripts/push_images.sh sast`, run `python scripts/enqueue_scan.py`, and tick B3's SAST half when it ends COMPLETED with 1 NEW.

### 2026-11-19, Allen (with Claude), B2 scratch volume

#### Done

* The pentest image now declares `VOLUME ["/scratch"]` after the `chown`, the same Fargate fix as PR #28 for the SAST image (Fargate mounts `/scratch` as root unless the image declares it a volume). Under `docker run --read-only --network none` the image writes to `/scratch` as UID 1000.
* The regression test that enforces this for every worker image is in #28. After #28 merges, merge main into this branch; the pentest stub line from #28 conflicts with this image, keep this file's version.

**Not yet verified:** on Fargate (B3 after A2).

**Next for Allen:** merge main once #28 lands and rerun the checks.

### 2026-11-11, Rohit (with Claude), Juice Shop target on ECS (D23 handoff)

#### Done

* `infra/terraform/juice_shop.tf` behind `enable_juice_shop` (off by default; needs `enable_private_workers`): Juice Shop in its own Fargate task with no task role, the verification facade in another with LabRole, both private with no public IP; the facade finds Juice Shop through a Cloud Map name, `juice-shop.ush.internal`. Security groups: Juice Shop takes 3001 from the facade only; the facade takes 3000 from the pentest worker and the API.
* **Fixed cost note:** about 0.04 USD an hour while on (0.5 vCPU and 1 GB plus 0.25 vCPU and 0.5 GB, and a small Cloud Map namespace charge), on top of the private worker endpoints. Turn it on for pentest sessions only.
* The facade's backend address is configurable (`JUICE_SHOP_BACKEND`, default `127.0.0.1:3001` for local and compose). ECR repos and `push_images.sh` targets added for `juice` and `juice-proof`.
* Posture tests: the Juice Shop task definition has no task role (mutation checked) and its only ingress is from the facade on 3001.

**Not yet verified:** on AWS, including whether Learner Lab allows Cloud Map. Was stacked on #24 and #22, both now merged. Reviewed by Allen on 2026-11-22: the bucket name now comes from `data.aws_s3_bucket.artifacts` (D24), and `terraform validate` passes on top of main.

**Next for Rohit:** fresh Learner Lab credentials, then A2.
**Handoff for Allen:** `workers/juice_shop/proxy.py` gained `JUICE_SHOP_BACKEND`; the default keeps local behaviour.

### 2026-11-02, Rohit (with Claude), review of PR #24 (B2)

#### Done

* Reviewed and verified B2: 243 tests, and the real owned target acceptance test passes on arm64 (ZAP against Juice Shop through the facade on an isolated network). Target safety, redaction, process cleanup and first writer wins hold up.
* Fixes pushed: the facade drops stalled clients after 10 s and refuses folded header values; ZAP no longer inherits AWS, ECS or job variables (the credentials endpoint stays out of its reach); the worker requires an IP literal before any DNS lookup and checks ownership again after the scan; tests use reserved `192.0.2.x` addresses.
* D23 records two deployment constraints: Juice Shop runs in its own task with no task role (it is exploitable by design and would otherwise expose LabRole), and what the worker's ownership check does and does not prove.

**Not yet verified:** on AWS.

**Next for Rohit:** when deploying the target, two tasks per D23, and make the facade's backend address configurable.
**Handoff for Allen** (not blocking): confirm ZAP makes no outbound calls with egress denied (the image test runs on an internal network, so a call would fail silently); check that the passive scan really finished before reading alerts (message count, a second `recordsToScan` check); pin boto3's dependencies; reuse one S3 client with short timeouts in the facade.

### 2026-11-02, Allen (with Codex), B2 private Juice Shop baseline

#### Done

* Synced D13 PR #22 with main, preserving both task/contract/threat-model updates; 213 tests and all checks passed, and its CI is green. It remains a draft requiring joint agreement. B2 is stacked on that branch to consume the allowlist interface without changing its policy.
* Built a pinned Python 3.12/ZAP 2.17.0 worker and an owned Juice Shop 20.3.0 target with a verification facade. The worker supports private IP literals inside the configured allowlist on HTTP port 3000, rechecks live ownership against the current proof object, and makes four fixed same-origin passive requests with redirects disabled. No crawler, browser execution or active attacks are enabled; this is bounded baseline coverage.
* Added scan-wide deadlines, scanner process-group cleanup, private reports omitting evidence/query values, conditional first-writer-wins uploads and safe error/exit behavior. Existing core ZAP parsing and SARIF work with the emitted report.
* The facade serves the proof and proxies only to the fixed local app. A deployed facade reads the public proof from the private artifact bucket, allowing publication/rotation without task replacement or IP changes. Local tests use fixture proof. Added C1/C3/C5 documentation and D23; D22 remains reserved by B1 PR #23.
* Verification: 243 Python tests pass, one Docker acceptance test is explicitly opt-in; real production-image checks pass for arm64 and amd64 against the owned Juice Shop with no published ports. Scanner runs UID 1000, read-only root and scratch-only writes. Tests model the registered-target handoff and exercise actual proof checks, ZAP, core parsing and SARIF, with fake S3 only. Ruff, Pyright, Markdown lint and Terraform formatting pass.

**Still unverified:** private ECS target hosting, ECR push and real AWS API/S3/processor flow. B2 and B3 stay open until deployment checks pass. No AWS resources were created.

**Hourly cost note:** a persistent Juice Shop/facade Fargate service adds metered cost; provision it only for the demo session and include it in teardown. Proof retrieval uses the existing S3 gateway endpoint, without a new NAT/SSM interface endpoint.

**Next for Rohit:** review D13 #22 before B2; add target ECR/push wiring and a private ECS service with Juice Shop on 3001 and facade on 3000 in one task, existing LabRole, no public IP/ALB. Permit port 3000 only from API/pentest security groups and S3 endpoint access. Register the task's private IP, publish the returned proof at `targets/juice-shop-verification.txt` with SSE AES256, then verify/scan. After #22 merges, merge main into and retarget the B2 PR before final review. No Track A implementation is included in the B2 diff.
**Next for Allen:** address B2 review and run its deployed acceptance after A2/target hosting; retain separate B1 #23 and console #4 review work. Active attack coverage remains a separate scope decision; B5 must measure this baseline's actual detection.

### 2026-11-02, Rohit (with Claude), review of PR #4 (B4 console hardening)

#### Done

* Reviewed the sign in, throttle, BFF and session code: the throttle keys on the address the ALB appends, sign in and BFF POSTs need JSON and a matching Origin, BFF paths are allowlisted and pinned under `/api/` on the API origin, the API key stays server side, sessions and passwords use HMAC with constant time compares. No blocking issue.
* Verified: typecheck, lint and production build clean; `npm test` 12 of 12 after the build.
* Took Allen's CI handoff: the dashboard CI job now runs `npm test` after `npm run build`.

**Not yet verified:** on the deployed ALB (B4).

**Handoff for Allen:** low priority: the sign in failure map is never pruned, so it grows with every distinct address; prune expired entries when it gets large.

### 2026-11-02, Allen (with Codex), B4 console review fixes

#### Done

* Merged current main into PR #4, preserving both session histories and the existing compose API-key configuration.
* Fixed the sign-in throttle bypass: only the last client address appended by our single trusted ALB is used; changing a supplied forwarding prefix no longer creates a fresh counter.
* Added 12 dashboard regression tests, including requests to a real local production Next.js server: eight failures then lockout with rotating forged prefixes, HTTP/HTTPS cookie flags, Origin and JSON checks, unsigned/tampered sessions, BFF traversal and controlled upstream failure responses. No new dependencies.
* Python: 179 tests and Ruff pass. Dashboard: typecheck, lint, production build and all 12 regression tests pass. README documents the ALB trust boundary and the per-process limiter.
* C6 and AWS interfaces are unchanged. B4 stays open until the deployed browser demo succeeds.

**Not yet verified:** the console through the deployed ALB. PR #4 still needs Rohit's review; its author cannot approve it.

**Next for Rohit:** review PR #4; add `npm test` after `npm run build` in the dashboard CI job (shared CI handoff; tests currently run locally). A2 remains the first AWS task.
**Next for Allen:** B1 course SAST worker after the console review fixes; B4's deployed browser check waits for A13 on AWS.

### 2026-11-02, Rohit (with Claude), review of PR #23 (B1)

#### Done

* Reviewed B1 and verified it: 209 tests, and all five real image tests pass on arm64 with the actual scanners.
* Fixed a fingerprint collapse. Semgrep OSS reports every snippet as `requires login`, so every SAST fingerprint was rule plus file only (before this PR too): two different findings of one rule in one file merged into one, and a new injection beside a suppressed one would pass the PR gate. The worker now sends a SHA 256 digest of the whitespace normalized flagged lines as the snippet (no source text leaves the worker), which restores D9. New unit tests and a real image test prove distinct fingerprints and stable ones when code moves.
* Also: the worker logs the exception class (never its text) when a scan fails; a test forbids `$` metavariables in rule messages; a unit test pins the security relevant scanner flags, since CI does not run the image tests; C1 says the worker exits 1 only when it cannot write its report.

**Not yet verified:** on AWS (B3 needs A2).

**Handoff for Allen** (follow ups, not blockers):

* Gitleaks `dir` mode skips `.git/`: a token in an uploaded `.git/config` is not reported (checked with the image).
* D12 now says the team builds the scanners; please point to where the course confirmed that, since the original text cited the brief.
* Pin Semgrep's transitive dependencies with hashes (`--require-hashes`), consider a CI job that builds the image and runs `tests/test_sast_image.py`, and consider Semgrep `--max-memory` against the 1 GB task.

### 2026-11-02, Allen (with Codex), B1 real offline scanner

#### Done

* Allen clarified that the team must build the scanners; no course code will arrive. Corrected D12, active onboarding/task instructions, and added D22 for the implementation choices.
* Built the real SAST image: digest-pinned Python 3.12, Semgrep 1.183.0, checksum-verified Gitleaks 8.30.1 and nine project-owned offline rules. Reused existing core parsers; no new tool names or Python dependencies in core/Lambdas.
* Disabled uploaded scanner-policy overrides and inline suppression controls. The exact-fingerprint ignore regression exposed Gitleaks' implicit source-root ignore loading; the wrapper neutralizes it while still scanning its contents and preserving original finding paths. Reports validate finding locations and omit source snippets, metavariables, matches and secret values before upload. Tool failures/incomplete reports fail closed.
* B1 acceptance passed with actual scanners on amd64 and arm64: UID 10001, read-only root, no network, only `/scratch` writable; valid envelopes parse through core. Checks cover all nine seeded code findings, safe code, forged ignore/config files, synthetic-secret redaction, stable rescan fingerprints and hostile archives. Source is analyzed without execution. B1 ticked for this local acceptance; B3/AWS checks remain open.
* Added report and installer-checksum regressions alongside lifecycle tests, including a deadline exception that cannot be misclassified as retryable storage I/O. Full verification: 209 Python tests pass; five opt-in image tests pass on both architectures; Ruff, Pyright, Markdown lint and Terraform formatting pass. CONTRACTS C1/C3 now state the existing conditional-write rule and filtered SAST output; producers, existing consumers and tests were verified together.

**Not yet verified:** ECR push and real ECS/S3/processor integration (B3, after A2). No AWS resources were deployed.

**Next for Rohit:** review this B1 PR, including shared contracts (PR #22 also edits CONTRACTS); ensure `scripts/push_images.sh` builds `linux/amd64` on ARM laptops before B3, since current Fargate defaults to x86_64. Keep A2 first; no Terraform change was made here.
**Next for Allen:** address B1 review, then B2 with the same worker lifecycle protections and the D13 target allowlist agreement. PR #4 remains independently ready for Rohit's review.

### 2026-11-02, Allen (with Codex), B1 lifecycle foundation

#### Done

* Started B1 independently from current main on `allen/b1-sast-worker`; PR #4 remains on its own branch for Rohit's review.
* The SAST wrapper now enforces one scan-wide deadline, kills scanner descendants on interruption, writes fixed error categories without exception text, and preserves the first worker/reaper report with conditional writes. Only S3 conditional conflicts are retried, bounded to three identical payloads; storage failures remain visible to the reaper.
* Added 14 worker lifecycle tests. Full checks: 193 Python tests, Ruff, Pyright, Markdown lint and Terraform formatting pass.
* A temporary lifecycle-only image passed as UID 10001 with a read-only root, no network and only `/scratch` writable. It produced a processor-readable fixture envelope, preserved the first report and wrote a timeout envelope. The harness used fake storage and fixture scanner outputs.
* No changes to core, contracts, services or infrastructure. No AWS deployment.

**Still needed:** D12's course `sast/` source and output format are absent from this checkout and nearby course folders. Asked Allen for a local path or repository link. Real scanner/parser integration, pinned binaries/rules and the real-image acceptance run remain incomplete; B1 is unchecked. Lifecycle work is committed locally, not published as a completed scanner.

**Next for Rohit:** review PR #4 and continue A2; no pipeline interface change is required by this foundation.
**Next for Allen:** provide the course scanner location, then integrate its tool and parser on the B1 branch and run the real read-only image check.

### 2026-11-02, Allen (with Codex), open PR review and integration

#### Done

* Reviewed all ten open PRs against repository standards and their task requirements. Squash merged the ready A3, A4, A8, S1, S2, S3 and S4 changes in dependency order, preserving both contributors' shared log and runbook additions when syncing with main.
* Python 3.12 tests and Ruff passed on synchronized branch heads. GitHub checks are required on each final head before merging. Application code in the original checkout was preserved.
* CONTRACTS C6 changes in S1 document requester validation; producers, consumers and regression tests were reviewed together.
* Left PR #4 draft: login throttling trusts a client-controlled forwarding-header entry, regression tests are missing, and the branch conflicts. Its author cannot supply the required teammate review.
* Left PR #22 draft: D13 still needs explicit joint agreement and the pentest worker allowlist handoff. Review comments are posted on both drafts.

**Not yet verified:** live AWS deployment and smoke/load/reaper checks, demo rehearsal, measured spend, and the deployed console flow. Their acceptance boxes remain open.

**Next for Rohit:** A2 with fresh Learner Lab credentials, then the documented smoke and fake-worker runs; review PR #4 after Allen fixes it.
**Next for Allen:** fix PR #4's trusted client address and add regression tests, resolve its main conflicts, then B1; discuss D13 before completing the private-target worker integration.

### 2026-10-31, Rohit (with Claude), D13 private target allowlist (draft for Allen)

#### Done

* Proposed D13 as a draft PR, tests first since `targets.py` is a hard rule file. `parse_allowed_networks` only accepts networks inside private ranges and refuses ones holding the metadata address; `validate_target_url(..., allowed_networks=...)` accepts a private address only inside the allowlist and never loopback, link local (metadata, ECS credentials), multicast or reserved addresses. 21 new target tests, including a hand built allowlist that tries to open metadata and loopback.
* Security review fixes: numeric hosts in octal, hex or short form are refused and IP literals are stored canonically (a scanner could read `012.024.012.005` as a different host); a private target must be an IP literal, so DNS cannot be switched under the scanner; IPv6 forms wrapping an IPv4 address (NAT64, 6to4, compatible) are never targets and mapped ones are judged as the IPv4 inside; target verification returns a generic error so it cannot be used to map open ports. The API config test now runs in a subprocess.
* The API reads `PENTEST_ALLOWED_NETWORKS` at startup (a bad value stops it) and uses it for registration and verification. Terraform sets it to the private subnet CIDRs for the API and the pentest task. The existing `allow_private` local switch is unchanged.

**Not yet verified:** on AWS; needs Juice Shop (B2).

**Next for Rohit:** wait for Allen's answer on D13.
**Handoff for Allen:** please review the D13 draft. If you agree, `workers/pentest/entrypoint.py` should call `validate_target_url(TARGET_URL, allowed_networks=parse_allowed_networks(os.environ.get("PENTEST_ALLOWED_NETWORKS", "")))`; the task definition already passes the variable (C1). Until then a private target passes registration but the worker refuses it (fails closed). Register Juice Shop by its private IP address.

### 2026-10-31, Rohit (with Claude), S4 cost estimate

#### Done

* `docs/COST.md`: unit prices read from the AWS pricing pages, a per component monthly estimate, per session hour costs, and a comparison with the proposal.
* Finding: left running all month the built design is about 49 USD, over the 35 USD target. The proposal did not count public IPv4 charges (about 11 USD a month for the ALB and the API task), and the Fargate API task is about 3 USD more than the t3.small. Per session hour it is about 0.06 USD, so with `make destroy` after every session the real spend stays small.

**Not yet verified:** the measured column needs Learner Lab spend after a full session.

**Next for Rohit:** Learner Lab credentials, then measure.
**Next for Allen:** worth knowing for the report: the 35 USD figure needs updating.

### 2026-10-31, Rohit (with Claude), warnings guarded in CI

#### Done

* CI has a `lint` job running Pyright and markdownlint at pinned versions, so the zero warning state from the earlier cleanup cannot drift. CI ruff now covers `scripts/` too. `make check` runs everything CI does except the dashboard build, and AGENTS.md points to it.

**Next for Rohit:** S4 cost estimate for the new design; Learner Lab credentials when ready.
**Handoff for Allen:** `.github/workflows/ci.yml` changed (shared). Run `make check` before pushing.

### 2026-10-31, Rohit (with Claude), S3 security posture draft

#### Done

* `docs/SECURITY_POSTURE.md` for the final report: what we protect and from whom, controls by layer (edge, data, compute, targets, pipeline) each with the test that checks it, how testing works, and known gaps with what production would do (HTTP only ALB, shared API key, shared LabRole, no sign in rate limit yet, D13, DNS from private workers, nothing run on AWS yet). It describes what the system does and measures; it makes no claim that it is secure.

**Not yet verified:** the controls on AWS.

**Next for Rohit:** review fixes on #16 and #17.
**Next for Allen:** check the console and pentest parts of SECURITY_POSTURE.md.

### 2026-10-31, Rohit (with Claude), S2 demo script draft

#### Done

* `docs/DEMO.md`: preparation checklist, a 10 minute run of show (who, what, which success criterion each segment proves, which task it depends on), the seven proposal metrics with how to measure each, and fallbacks for credentials expiring, a missed webhook and a slow first scan. Built from slide 9 of the proposal.

**Not yet verified:** not rehearsed; S2 stays open until a full rehearsal on AWS with measured numbers.

**Next for Rohit:** Learner Lab credentials, then the AWS checks and a rehearsal.
**Next for Allen:** read DEMO.md; segments 2, 4 and 5 are yours and depend on B1, B2, B4 and B5.

### 2026-10-31, Rohit (with Claude), S1 threat tests

#### Done

* T3: `new_job_item` refuses a blank requester or missing creation time, and the API schema rejects a whitespace only requester with 422 instead of letting it reach the table.
* T4 and T6: `tests/test_threat_posture.py` reads the Terraform and Dockerfiles (they cannot be planned without AWS): bucket public access block, encryption, versioning, upload expiry, 15 minute links; worker task definitions with a read only root, only `/scratch` writable, non root users; every worker image ending as a non root user. Each check was mutation tested: weakening the setting fails its test.
* THREAT_MODEL rows T3, T4 and T6 are done; T5's flood part waits for the load test run.
* Review fixes: one blank check (`str.strip()`) shared by the scan and suppress request models and core, so a character like `\x1f` can no longer pass the API and then fail in core with a 500; suppressions now need a requester too; the webhook answers 400 to a pull request without an author; the posture test checks each Terraform block it reads appears exactly once.

**Not yet verified:** nothing new on AWS.

**Next for Rohit:** Learner Lab credentials when ready. Code wise, nothing else in Track A needs writing before AWS.
**Handoff for Allen:** C6 note: `requester` must not be blank (422). Any new worker image must end with a non root `USER`; the posture test checks every `workers/*/Dockerfile`.

### 2026-10-30, Rohit (with Claude), A8 load test ready

#### Done

* `scripts/load_test.py` (`make load URL=...`): 20 SAST scans at once through the C6 flow (create, presigned upload, start), then polls each to the end. Reports p95, max, outcomes and lost jobs; passes at p95 300 ms or less with none lost.
* Tests: the flow and pass rules against a fake API (healthy burst, slow API, a job that never finishes, nearest rank p95), and the real HTTP and multipart upload code against a local HTTP server.
* Runbook has a load test section.
* Review fixes: a failed create, upload, start or poll is recorded as an error instead of crashing the run, and the other jobs are still tracked; the verdict uses the burst's p95 (create and start), since the number of polls depends on scan length and could hide a slow burst; at least 95 percent must complete (the proposal metric); ALB HTML error pages and dead connections become results, not crashes.

**Not yet verified:** A8's load check needs the API live (A13) on AWS.

**Next for Rohit:** S1 threat tests that need no AWS (T3, T4, T6). Learner Lab credentials when ready.
**Next for Allen:** unchanged; see Next steps.

### 2026-10-29, Rohit (with Claude), A4 fake worker ready

#### Done

* `workers/fake/`: a fake SAST worker for A4, with `FAKE_MODE` `crash` and `hang` builds for A7's AWS check (worker exits 1 without a report, worker overruns its time box). Writes with `IfNoneMatch`, runs as UID 10001, works on a read only root filesystem.
* Checked with 5 moto tests, and the built image under `docker run --read-only --network none`: crash exits 1, report mode loads the baked in sample and reaches the S3 upload, hang mode keeps running past its time box. That run caught a crash on import (the default sample path), fixed before commit.
* `scripts/push_images.sh fake` pushes it as `ush/sast`; `FAKE_MODE` goes only to that build. Runbook has the A4 and A7 procedure.
* `workers/fake/` sits in Track B's folder because PROGRESS assigns A4 to Rohit; the real workers are untouched.

**Not yet verified:** A4's check (job goes `QUEUED`, `RUNNING`, `COMPLETED` within 60 s) needs A2.

**Next for Rohit:** Learner Lab credentials, then A2, `make smoke` (A3), the fake worker run (A4) and the A7 checks.
**Next for Allen:** unchanged; see Next steps.

### 2026-10-29, Rohit (with Claude), A3 smoke test ready

#### Done

* `scripts/smoke_processor.py` (`make smoke`): two runs on a fresh project with the Semgrep sample, checking findings rows, a SARIF 2.1.0 file and `COMPLETED`, and zero NEW on the second run. A moto test runs it against the real processor code, standing in for the S3 event.
* The Semgrep sample moved to `tests/fixtures/semgrep.json`, shared by `test_normalize.py` and the smoke script.
* Still no AWS credentials on this laptop, so A2 has not started.

**Not yet verified:** A3's check (the script passing against real AWS) needs A2.

**Next for Rohit:** Learner Lab credentials, `make state`, `make secrets`, A2, then `make smoke`. A4 fake worker next in code.
**Next for Allen:** unchanged, see Next steps. PR #4 now conflicts with `main`; merge `main` into it before review.

### 2026-10-24, Rohit (with Claude), stack merged

#### Done

* Merged #5 (API key), #6 (design), then the A11, A7, A10, A12, A13, A9 and A8 stack (#7 to #13) into `main` with merge commits, since squashing a stack means force pushing every branch above it.
* Ticked A11 (its unit test check passed). Every other merged task waits for its AWS check.
* Added a Next steps section at the top of this file.

**Not yet verified:** anything on AWS.

**Next for Rohit:** see Next steps, starting with Learner Lab credentials.
**Next for Allen:** see Next steps, starting with the design review (S5).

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

### 2026-10-24, Rohit (with Claude), professor's review of the proposal

#### Done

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

#### Done

* `require_api_key` compares `X-API-Key` with `hmac.compare_digest` and fails closed: 503 when no key is configured, 401 for a missing or wrong key. Before this, an unset `API_KEY_PARAM` let every `/api` call through.
* Local runs can set `API_KEY` instead of `API_KEY_PARAM`; compose passes it to the api service as well as the console. SSM wins when both are set.
* `findings.suppress` returns 404 only when the finding does not exist. Other DynamoDB errors are no longer reported as "finding not found".
* New tests: `tests/test_api_auth.py` (key check plus a route table test that every `/api/*` route needs the key, `/health` and the webhook do not) and `tests/test_api_findings.py`. 57 tests pass. `fastapi` is now a dev requirement so CI can import the app.
* CONTRACTS C6 and THREAT_MODEL T1 updated.

**Not yet verified:** against a deployed API (A5).

**Next for Rohit:** A2 once Learner Lab credentials are in place.
**Handoff for Allen:** contract note in C6: with no key configured the API now answers 503, so a local console run needs the same `API_KEY` exported for both containers (compose already passes it). The console hardening items from the PR #2 review are still open.

### 2026-10-24, Allen

#### Done

* Closed the console follow-ups from the PR #2 review. The session cookie is Secure only when `x-forwarded-proto` is `https`, so login over the HTTP load balancer keeps the cookie.
* BFF segments must match `^[A-Za-z0-9_-]+$`, and the upstream URL has to stay on `/api/` of `API_BASE_URL`. POSTs require JSON and a matching `Origin`.
* Sign-in compares password HMACs and stops an address after 8 failures in 10 minutes. Compose publishes `127.0.0.1` only. The BFF fetch times out after 15 seconds and returns 502 when the API is down.

**Not yet verified:** a browser pass through the deployed ALB. B4 stays open. Rohit's API follow-ups are still his: `hmac.compare_digest` in `deps.py`, a narrower suppress error, and a test that every `/api` route requires the key.

**Next for Rohit:** A2, then those `services/` follow-ups before A5.
**Next for Allen:** B1 SAST worker.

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
