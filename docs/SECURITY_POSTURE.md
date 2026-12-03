# Security posture

What Unified Security Hub protects, how each layer is built, how we test it, and what we know is still weak.
Written for the final report (task S3). It describes what the system does and what our tests check; it is not a
claim that the system is secure.

**Status: draft for the report.** Each control below names the test that checks it in code. The stack has run on AWS since
2026-11-11, including a fresh rebuild on 2026-12-03 (private workers with no internet route, the reaper, one task per
scan, target verification, the console). The AWS checks and their results are in `docs/PROGRESS.md`. Open on AWS: a forced
CloudWatch alarm email and the request-flood part of T5.

## What we protect, and from whom

| Asset | Why it matters |
|---|---|
| Uploaded source code and PR zips | Customer code, often unreleased |
| Scan reports and findings | A map of where the code is weak |
| Secrets: API key, console password, session secret, GitHub token, webhook secret | Each one opens a door |
| The AWS account | Everything above lives in it |

We assume four kinds of attacker:

* **Anyone on the internet** who can reach the load balancer.
* **A pull request author** who sends hostile code or a hostile archive on purpose.
* **Someone forging GitHub webhooks** to start scans or fake results.
* **A compromised scanner**, if a scanner bug lets file contents take control of a worker.

The design follows one rule from the proposal: uploads and webhooks are hostile, and submitted code is analyzed,
never executed, imported, built or installed.

## Controls by layer

### Edge

* **API key:** every `/api` route needs `X-API-Key`. It is compared in constant time, and the API answers 503
  instead of letting calls through when no key is configured (`tests/test_api_auth.py`). A route table test fails
  if a new `/api` route is added without the check.
* **GitHub webhook:** the webhook Lambda checks the HMAC SHA 256 signature on the raw body before it parses
  anything (`tests/test_webhook.py`, `tests/test_webhook_lambda.py`). Each GitHub delivery ID maps to one job, so a
  replayed delivery creates no new scan. Repository names and commit IDs are validated before they reach a URL.
* **Console:** sign in sets an httpOnly session cookie. The browser never sees the API key; the console's server
  adds it when it calls the API.

### Data

* **One private bucket:** all four public access blocks on, AES256 encryption, versioning
  (`tests/test_threat_posture.py`).
* **Short lived access:** uploads and downloads use presigned links that expire after 15 minutes; uploaded source
  is deleted after 7 days.
* **Secrets:** in SSM Parameter Store, read at runtime. The console's secrets reach its container through the ECS
  task definition, so no value is in Terraform state, the repository or a shell script.
* **Scanner output:** the Gitleaks parser drops the secret it found and keeps only the rule, file and line
  (`test_gitleaks_never_keeps_secret`).

### Compute

* **Archives:** `safe_zip.py` rejects absolute paths, `../` and symlink members, and stops at 50 MB compressed,
  500 MB uncompressed, 20,000 files or a 100 to 1 compression ratio, checking while it reads rather than trusting
  the archive's own headers (`tests/test_safe_zip.py`).
* **Workers:** each scan runs in its own Fargate task as a non root user, with a read only root filesystem; only
  `/scratch` is writable (`tests/test_threat_posture.py` checks the task definitions and every worker image).
* **Network:** with private workers on, scan tasks run in a subnet with no route to the internet. They reach ECR,
  S3 and CloudWatch Logs only through VPC endpoints, and the S3 endpoint only allows our bucket. SAST cannot download
  rules or send data out; pentest can reach only our private subnets on the target port.
* **Time limits:** every worker gets a time box, and the reaper stops any task that overruns it.

### Pentest targets

* A pentest runs only against a registered target whose owner served our verification token.
* `validate_target_url` rejects private, link local and cloud metadata addresses, and URLs with credentials in
  them (`tests/test_targets.py`).

### Pipeline integrity

* **One task per scan:** the dispatcher claims a scan before it starts a task, so a duplicate queue message cannot
  start a second scan (`tests/test_dispatcher.py`).
* **Every scan ends:** a crashed, stuck or overrunning scan is ended by the reaper with a recorded reason, and a
  finished scan never changes again (`tests/test_reaper.py`, `tests/test_processor_states.py`).
* **Audit trail:** every job records who asked for it and when (`tests/test_jobs.py`), and every log line about a
  job carries its ID, so `scripts/trace_job.sh` can follow it end to end. Alarms email us on errors, stuck scans
  and a backed up queue.

## How we test it

Each STRIDE row in `docs/THREAT_MODEL.md` has tests in `tests/`, and CI runs them on every pull request. Tests use
moto or small fakes, never a live account. Checks that only AWS can answer (that a private task really has no
internet, that alarms really email) are listed as AWS checks in `docs/PROGRESS.md`.

## Known gaps

These are deliberate trade offs for a course project on AWS Academy Learner Lab, or work not done yet.

| Gap | Why | What production would do |
|---|---|---|
| The load balancer speaks HTTP, not HTTPS (D5) | Learner Lab gives us no domain, so no certificate | An HTTPS listener with an ACM certificate |
| One shared API key (D6) | Simple for a two person team | Per user sign in, for example Cognito |
| Every Lambda and task shares `LabRole` | Learner Lab cannot create IAM roles | One least privilege role per component |
| Console sign-in limit is per process | Eight failures per address in ten minutes; resets on restart | A shared limiter across replicas |
| Private pentest targets need an allowlist (D13, agreed) | A private target is accepted only as an IP literal inside our own private subnets; loopback, link local and metadata addresses never are | Scan public, verified targets only, with a worker security group limited to each target |
| Juice Shop is reached by task IP (D26) | Learner Lab denies Cloud Map, so the IP changes when the task restarts and `scripts/juice_backend.sh` must be rerun | Service discovery by name |
| DNS lookups can leave a private worker | Security groups cannot filter the VPC resolver | Route 53 Resolver DNS Firewall |
| The SAST benchmark is not independent | The new rules were written with the seeded app in view, and there is no clean twin, so 21 of 21 shows the rules fire on their patterns, not how they generalize or how many false positives they raise | The Juice Shop half of B5 and a clean-code twin |
