# Decisions

Short record of choices and open questions. Add new ones at the bottom with the next number.

**D1 Learner Lab constraints.** Region us-east-1. We cannot create IAM roles, so every service uses `LabRole` and EC2 uses `LabInstanceProfile`. Sessions expire, so run `make destroy` when done and redeploy with Terraform.

**D2 What fails a PR.** HIGH or CRITICAL findings whose status is NEW or REGRESSED. A fixed issue coming back counts as newly introduced by that PR. OPEN and SUPPRESSED never fail the gate.

**D3 Lifecycle baseline.** Compare against the latest state of the same project and branch. If the branch has no history (first scan of a new PR branch), use the PR base branch, so old debt on main does not fail a fresh PR.

**D4 SAST egress.** Goal: no internet for SAST tasks. Phase 1 (now): default VPC public subnets, security group allows only outbound 443 (needed for ECR, S3, Logs without NAT). Phase 2 (A9): private subnets with an S3 gateway endpoint (free) and ECR api, ECR dkr and CloudWatch Logs interface endpoints (small hourly cost, so create them only for demo sessions). GitHub code is fetched by the webhook Lambda (D18), never by workers. **Open:** confirm interface endpoints are allowed in Learner Lab. **Replaced by D15**, built in A9.

**D5 HTTP on the ALB.** Learner Lab gives us no domain, so no ACM certificate. HTTP for development; mention in the report that production uses an HTTPS listener with ACM. **Open:** try a self signed cert imported into ACM for the demo.

**D6 Auth.** MVP uses one shared API key stored in SSM and sent as `X-API-Key`. Cognito is out of scope unless time allows.

**D7 Worker crashes.** Workers always write an error envelope on handled failures. Crashes, OOM kills and timeouts write nothing, so the job would hang in RUNNING. **Open:** EventBridge rule on ECS Task State Change (STOPPED, exit code not 0) to a small Lambda or the processor that marks the scan FAILED (task A7). **Extended by D16.**

**D8 Concurrency cap.** The dispatcher defers a job by resending it with a delay and a counter instead of failing the SQS message, so the 3 receive attempts before the DLQ are reserved for real errors.

**D9 SAST fingerprint ignores line numbers.** Rule plus file plus normalized snippet hash. Moving code does not create a new finding; editing the flagged line does.

**D10 Secrets.** Webhook secret, GitHub token and API key live in SSM Parameter Store, written by `scripts/create_secrets.sh`, never in Terraform state or the repo.

**D11 Gitleaks output.** The parser drops the secret and match text. Only rule, file and line are stored.

**D12 Scanner implementation (corrected 2026-11-02).** Allen clarified that no scanner code is supplied by the course: the team builds the workers. B1 uses pinned Semgrep and Gitleaks with project-owned offline code rules and Gitleaks' bundled secret rules; B2 builds the ZAP worker. Reuse the existing C3 tool names and parsers. The earlier instruction to obtain course `sast/` and `pentest/` code was an incorrect assumption; D22 records the implementation choices.

**D13 Private practice target.** The course brief says the vulnerable API (Juice Shop) must stay private to our VPC and never be exposed publicly. `validate_target_url` blocks every non public address unless `allow_private` is set, which is right for customer targets but also blocks a private Juice Shop. **Agreed by Rohit and Allen on 2026-11-22 (#22, merged).** The fix is a config allowlist of our own VPC CIDR that `validate_target_url` accepts, while link local and metadata addresses stay blocked, plus pentest worker egress limited to that CIDR during the demo. Tests come first, since `targets.py` is a hard rule file. Needs agreement from both of us because it touches B2. **Implementation (#22):** `parse_allowed_networks` accepts only networks inside RFC 1918 or IPv6 unique local ranges, refuses anything holding the metadata address, and fails at startup on a bad value; `validate_target_url` then accepts a private address only inside the allowlist, and never loopback, link local, multicast, unspecified, reserved or metadata addresses, nor IPv6 forms that wrap an IPv4 address. A private target must be given as an IP literal (a name could be re-resolved by the scanner), and numeric hosts must be plain dotted decimal; the stored URL is the canonical form. Terraform sets the allowlist to our private subnets for the API and the pentest task.

**D14 Console.** The dashboard is a Next.js app in `dashboard/`, next to the API (one ECS task since D18, an EC2 instance before). The ALB sends `/api/*` and `/health` to port 8000, `/webhooks/*` to the webhook Lambda (D18), and every other path to port 3000. The browser holds an httpOnly session cookie. The Next server adds `X-API-Key` when it calls FastAPI. DynamoDB stays the system of record. Local UI uses `deploy/compose/compose.yaml`.

Decisions D15 to D21 come from the professor's review on 2026-10-24. Reasoning and the diagram are in [ARCHITECTURE.md](ARCHITECTURE.md). **Status: agreed by Rohit and Allen** (task S5, settled when Allen approves the S5 pull request). Either of us can still reopen one with a new decision.

What has run on AWS so far (Learner Lab, 2026-11-11; details in the PROGRESS session log):

| Decision | Evidence on AWS | Still open |
|---|---|---|
| D15 Network | A9: the real SAST image completed from the private subnet, through the ECR, Logs and S3 endpoints, with no internet route | Pentest on Juice Shop (D13, #22 to #25) |
| D16 End states | A7: a crash, a hang past the time box and an image that cannot be pulled all ended FAILED with an alert published | Alert email delivery |
| D17 One task per scan | A11: two deliveries of one message started one task | |
| D18 API host independence | | The API service, ALB and webhook (A13, A12) |
| D19 Terraform state | A10: the lock stopped a second plan; a fresh checkout planned no changes | |
| D20 Polling | | The console against the live API (B4) |
| D21 Tracing | `trace_job.sh` followed a real job across the dispatcher, worker and processor logs; tasks carry the `job_id` tag | Alarm email (A8) |

**D15 Network.** We create our own VPC (10.20.0.0/16, two AZs) instead of using the default VPC.

* Public subnets hold the ALB and the API and console service. Its security group accepts traffic only from the ALB.
* Private subnets, with no internet route, hold the SAST and pentest tasks and Juice Shop.
* Workers reach AWS through an S3 gateway endpoint (free) plus ECR API, ECR Docker and CloudWatch Logs interface endpoints (about 22 USD per month in one AZ).
* The endpoints exist only when `enable_private_workers = true`, during demo and test sessions. Otherwise workers keep the public subnet setup from D4 phase 1.
* No NAT gateway (about 33 USD per month, and it would give SAST internet access).
* Lambdas stay outside the VPC.
* The pentest worker is private, because its only target is our private Juice Shop (D13).

**D16 Every scan reaches an end state.** Per scan: `QUEUED`, `STARTING`, `RUNNING`, then `COMPLETED` or `FAILED`. Terminal states never change: every write is conditional on the scan still being `STARTING` or `RUNNING`.

* Workers time box themselves with `SCAN_TIMEOUT_SECONDS` (SAST 600, pentest 1800) and write an error envelope when it runs out.
* A reaper Lambda covers every other failure by writing the missing report as an error envelope, only if none exists:
  * ECS `STOPPED` events for a task that left no report (crash, out of memory, failure to start, exit 0 without writing).
  * A sweep every 5 minutes for scans past their time box plus 5 minutes (their task is stopped), scans stuck in `STARTING`, jobs stuck in `FETCHING_SOURCE`, and scans still `QUEUED` 75 minutes after the job was queued. It scans the jobs table with a filter; no extra index at our size.
* A scan waiting for a slot is re-sent every 30 to 45 s, not on a growing delay. The dispatcher never claims a scan whose job was queued more than an hour ago, and the reaper fails it at 75 minutes on the same clock (`updated_at`), so the two never act on the same scan. Found on AWS on 2026-11-20: a delay of 30 s times the attempt number left free slots idle (60 launches in 30 minutes against a cap of 4), and nothing ended a scan whose message reached the dead letter queue.
* The processor stays the one writer of outcomes, alerts and PR statuses, so every failure looks the same downstream.
* Changes C1 (`SCAN_TIMEOUT_SECONDS`) and C4 (`STARTING`, `started_at`).

**D17 One task per scan.** Before calling `RunTask`, the dispatcher claims the scan with a conditional update from `QUEUED` to `STARTING`; only one delivery of a message can win. `RunTask` gets `clientToken = "{job_id}:{scan_type}"`, so a retry after a crash returns the same task. The SQS event source mapping uses `maximum_concurrency = 2`. That is not reserved concurrency: throttled SQS invocations count as receives and could push good jobs to the dead letter queue. The cap may then overshoot by one task, which is acceptable.

**D18 API host independence.** The GitHub webhook becomes a Lambda that the ALB invokes for `/webhooks/*`. It checks the HMAC, downloads the PR zip into S3 under a size limit, and enqueues the job. The API and the console run as one ECS Fargate service with two containers on ports 8000 and 3000, replacing the EC2 instance, so ECS restarts a failed task. The ALB path rules from D14 stay. Scans already queued never depended on the API host.

**D19 Terraform state.** The state lives in an S3 backend with `use_lockfile = true`. That's S3 native locking; the DynamoDB lock table is deprecated.

* The bucket is `ush-tfstate-{account_id}`: versioned, encrypted, public access blocked.
* `scripts/bootstrap_state.sh` creates it outside the main stack, so `make destroy` keeps it.
* The backend block is partial, and `make init` passes the bucket name.
* The shared demo stack lives in Rohit's Learner Lab account. Allen can run his own copy, with its own state, in his account.
* CI keeps `init -backend=false`.
* One Terraform root with one file per concern; no modules until something is reused.

**D20 Dashboard status by polling.** The job page polls `GET /api/scans/{job_id}` every 3 s while the job is in flight, slows to 10 s after 2 minutes and 30 s after 10 minutes, and stops at `COMPLETED` or `FAILED`. It does not poll in a hidden tab and refetches on focus. The job never depends on the browser; GitHub status and SNS email cover closed tabs. No WebSockets.

**D21 Tracing by job ID.** `job_id` is the correlation ID everywhere.

* Every log line about a job contains its job ID, so a Logs Insights text search across the log groups traces it (no JSON logging needed).
* Tasks carry a `job_id` tag, because `startedBy` cuts the ID at 36 characters.
* `scripts/trace_job.sh` shows the job item, task stop reasons, S3 objects and log lines for one job.
* Alarms (A8), all to SNS:
  * dead letter queue not empty
  * oldest queue message over 10 minutes
  * Lambda errors
  * reaper failures
  * stuck scans found by the sweep
  * ALB 5xx: any 5xx from the API or console in 5 minutes; more than five 503s from the load balancer itself in 5 minutes, because it answers 503 while no task is healthy, as during a deploy (2026-12-03)

**D22 Offline SAST implementation.** B1 runs Semgrep 1.183.0 and Gitleaks 8.30.1 in one non-root image, with a digest-pinned Python 3.12 base. Gitleaks release archives are SHA256 checked for amd64 and arm64. Python scanner/SDK versions are pinned; their transitive dependencies follow the upstream dependency constraints.

* The nine project-owned Semgrep rules cover selected Python, JavaScript/TypeScript and Java code patterns: request-derived SQL/shell commands, dynamic evaluation, unsafe Python YAML loaders and disabled Python TLS verification. This is an initial rule pack, not comprehensive detection; OSS taint analysis does not prove whole-program safety. The B5 benchmark remains separate.
* Gitleaks uses its embedded default rules through an explicit trusted config. Both scanners ignore uploaded suppression controls: Semgrep ignore files, Git ignores and `nosemgrep` comments; Gitleaks configs, ignore files and allow-comments. Gitleaks also loads a source-root ignore file despite the explicit CLI ignore path, so the worker temporarily scans that file under a fresh ordinary filename and maps findings back to its original name; its contents are still scanned. Suppression remains an API finding action with a recorded reason. The pinned Semgrep version supports the internal `--x-ignore-semgrepignore-files` flag; image acceptance tests must recheck this on upgrades.
* Binaries and rules are installed at build time. Runtime metrics/version checks are disabled; scans pass with no network. The worker never executes/imports/builds/installs uploaded source.
* Before upload, report adapters validate findings and keep only rule, message, severity/CWE, relative file and line metadata. Source snippets, metavariables, matches and secret values are omitted; Semgrep findings carry a SHA 256 digest of the flagged lines as their snippet so fingerprints stay distinct (D9). C3 retains the existing native tool structures with optional sensitive fields removed; existing parsers need no change.
* One scan-wide deadline covers download, extraction and both tools; interrupts kill scanner process groups. Report writes preserve the first report using `IfNoneMatch="*"` and retry only conditional conflicts, bounded to three attempts.

Sources: [Semgrep CLI](https://docs.semgrep.dev/cli-reference), [Gitleaks config and CLI](https://github.com/gitleaks/gitleaks/tree/v8.30.1), [Gitleaks release checksums](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1).

**D23 B2 owned-target baseline (proposed for review).** D22 is reserved by B1 PR #23. B2 is stacked on D13 PR #22 and does not merge or mark that private-target policy as agreed. It adds a pinned ZAP 2.17.0 passive baseline over four fixed same-origin Juice Shop paths, with redirects disabled and no spider/browser/active attacks. This is bounded header/response coverage, not a full attack scan; B5 must measure actual detection.

The owned target pairs pinned Juice Shop 20.3.0 on port 3001 with a fixed-backend verification facade on port 3000, on a private network without public exposure. The API still enforces registration/verification; before ZAP starts, the worker also validates the URL/allowlist and compares a live proof with `targets/juice-shop-verification.txt` in its artifact bucket. The facade reads that same public proof object, allowing proof updates without replacing the task and changing its registered IP. Local tests use a static fixture proof; deployment uses S3, reachable through the existing gateway endpoint. No new secrets, IAM roles or fixed-cost endpoints are required. Private ECS deployment is a Track A handoff; the new metered target service must be included in session teardown.

Review of #24 (Rohit, with Claude Code) added two constraints:

* **Juice Shop runs without a task role.** Every container in an ECS task can reach the task role's credentials at 169.254.170.2, and Juice Shop is built to be exploited (SSRF, XXE, file read). Sharing a task with the facade would hand LabRole to anyone who solves a challenge. Deploy two tasks: the facade with LabRole (it reads the proof from S3) and Juice Shop with no task role, its security group open on 3001 only to the facade. The facade's backend address must become configurable for this; Track A makes that change with the deployment.
* **What the worker's ownership check means.** It confirms the host serves the current content of the one proof object, re-checked after the scan in case the task behind the IP changed. It does not tie the job to a target ID; that binding is the API's per target verification, and the worker is limited to port 3000 in our private subnets. Enough for one demo target; a per target proof key is the upgrade if more are added.

Sources: [ZAP API](https://www.zaproxy.org/docs/api/), [silent mode](https://www.zaproxy.org/faq/what-calls-home-does-zap-make/), [Juice Shop release](https://github.com/juice-shop/juice-shop/releases/tag/v20.3.0).

**D24 The artifacts bucket lives outside Terraform.** Learner Lab's service control policy denies `s3:GetBucketObjectLockConfiguration`, and the AWS provider's `aws_s3_bucket` resource reads it on every create and refresh, so the first apply failed (A2). The bucket is now made the same way as the state bucket (D19).

* `scripts/bootstrap_state.sh` creates `ush-artifacts-{account_id}` next to `ush-tfstate-{account_id}`: versioned, encrypted, public access blocked. It is safe to rerun, and `make init` runs it, so `plan`, `apply` and `destroy` work whether or not the buckets exist yet.
* Terraform reads the bucket with `data "aws_s3_bucket"` and still owns its settings: public access block, encryption, versioning, the `uploads/` lifecycle rule, CORS and the processor's event notification.
* Both names are predictable, so every bootstrap call passes `--expected-bucket-owner`, and Terraform sets `expected_bucket_owner` on the settings that accept it. A bucket that exists in another account stops the bootstrap with an error instead of being used.
* `make destroy` removes the Terraform-owned settings, then runs the bootstrap again so the bucket keeps its public access block, versioning and encryption.
* **Retention:** the bucket and its objects outlive `make destroy`. That includes uploaded source zips (submitted code), raw reports and SARIF files. Before D24, `force_destroy` deleted them at the end of each session. Uploads expire under the lifecycle rule only while the stack is up. To delete everything, empty the bucket, including old versions, from the S3 console. A Learner Lab reset deletes it too. At course scale the storage costs cents.
* The bucket name no longer needs a random suffix, so the `random` provider is gone.

**D25 The API service gets 1 vCPU.** A8's load test on 0.5 vCPU had a burst p95 of about 1.5 s against a 300 ms target, with every scan completing. Twenty scan starts at once are CPU bound: each signs several AWS requests and checks the zip, and on half a vCPU they queue. Streaming the zip (#31) cut start's p95 to about 1 s, not enough. The service now runs 1 vCPU and 2 GB, the smallest memory Fargate allows with 1 vCPU. Rohit approved the cost on 2026-11-20. Measured on 1 vCPU the same day: burst p95 474 and 521 ms in two runs, with 40 of 40 scans completed, so 1 vCPU roughly halves the burst latency but does not meet 300 ms on its own. We keep it as an improvement while an asynchronous start is discussed; if that lands, 0.5 vCPU may be enough again. It costs about 0.025 USD an hour more while `enable_api` is on (COST.md). The other way, a start that returns before the zip check, would change the API contract, so it is proposed to Allen rather than built (handoff in the 2026-11-20 session log).

**D26 The Juice Shop facade finds Juice Shop by task IP, not Cloud Map.** Learner Lab's `voclabs` role has no `servicediscovery` permission: `terraform apply` failed on `aws_service_discovery_private_dns_namespace` with `AccessDeniedException: servicediscovery:CreatePrivateDnsNamespace` (2026-11-23, again 2026-12-01). ECS Service Connect also needs a Cloud Map namespace, so it is no way around it. This replaces the Cloud Map name `juice-shop.ush.internal` in D23 and keeps D23's two tasks and Juice Shop's missing task role.

* `juice_shop.tf` no longer creates a namespace or a discovery service. The facade's `JUICE_SHOP_BACKEND` is the new variable `juice_shop_backend` (default `127.0.0.1:3001`).
* `scripts/juice_backend.sh` runs after the first apply, reads the Juice Shop task's private IP with `ecs describe-tasks`, and applies it as `juice_shop_backend`.
* **Cost of the choice:** the IP changes whenever the Juice Shop task restarts, so the script must be rerun. It writes the address to `infra/terraform/juice_backend.auto.tfvars` (gitignored), which Terraform loads on every apply, so a plain `make apply` afterwards keeps it; extra arguments such as `-var enable_api=false` pass through to its apply. The script and the variable accept only an IP in our private subnets on port 3001 (or the `127.0.0.1` placeholder). A stale IP after a restart fails closed: the facade's egress rule references the Juice Shop security group, not a CIDR, so it cannot reach another host that took the IP. That rule must stay a security group reference. Fine for demo sessions; a stable address (one task with two containers) would give up D23's role split.

**D27 Starting a scan does not check the zip; the worker does.** A8's burst of 20 starts missed its 300 ms p95 on 1 vCPU (474 to 543 ms, D25) because each start downloaded and checked the whole zip inside the request. The SAST worker already checks the archive before any scanner runs (`safe_extract_or_clean`) and reports an unsafe one as an error, which ends the job `FAILED` through the normal processor path, with an alert (`tests/test_sast_worker.py::test_hostile_archive_is_rejected_before_scanners_and_its_name_is_not_disclosed`, `tests/test_processor_states.py::test_an_error_report_fails_an_unfinished_scan_and_alerts`). Start now only confirms the upload exists (one S3 HEAD) and queues the job. Trade-offs: a hostile zip is refused a few seconds later, by a short Fargate task, instead of with a 400, and the console learns of it from the job status rather than the start response. A job with both scan types and a hostile zip now runs its pentest half against the verified target while the SAST half fails. Size is still capped by the presigned POST (50 MB) and the worker's limits. Start also claims the job with a conditional write before sending its message, so two concurrent starts queue it once (the second gets 409), and a failed send gives the job back. The burst p95 with this change is not measured yet; if it meets 300 ms, D25's 1 vCPU can be revisited. Proposed to Allen on 2026-11-20; built by Rohit on 2026-12-02 and held for Allen's review. **Measured 2026-12-03 (Allen's lab, 1 vCPU):** burst p95 483 and 478 ms warm and 956 ms on the first burst after a deploy, against 474 to 543 ms before this change, so it did not change the result and D25's 1 vCPU stays. Per call: `create` p95 254 ms and `start` p95 501 ms; alone, `create` takes 74 ms and `start` 97 ms (health check 67 ms), so a start with 20 at once takes four to five times as long. The load balancer's `TargetResponseTime` for the burst minutes was about 365 ms at p95. The API task's one-minute CPU average peaked at 8 percent, but a one-second burst does not show in a one-minute average, so whether it is CPU (one Python process) or something else is not settled.

**D28 The console serves its own fonts.** `next/font/google` downloads each font file while `next build` runs. On 2026-12-03 Google Fonts began answering with file URLs that have no extension (`fonts.gstatic.com/l/font?kit=...`), and Next 15.5.28's loader reads the extension from the URL, so a build that does not hit its local font cache crashes with `Cannot read properties of null (reading '1')`. The `web` image build failed this way while a local build passed on a warm cache; Next 15.5.29 and 16.0.0 have the same code, so an upgrade would not help. `dashboard/app/layout.tsx` now loads the latin subsets of the same three families with `next/font/local` from `dashboard/app/fonts/` (132 KB of woff2, SIL OFL 1.1). The appearance is unchanged, there is no new dependency, and neither the build nor the browser contacts a third party. Cost of the choice: other scripts (non-latin text) fall back to the system font, and a font update means replacing the files by hand.
