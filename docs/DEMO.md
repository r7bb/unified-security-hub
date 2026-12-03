# Demo script

The run of show for the final presentation (task S2). It follows the success criteria on slide 9 of the
proposal: what a complete demo includes, and the metrics we promised.

**Status: the technical path is tested, a timed rehearsal is not.** On 2026-12-03 every step below that needs AWS ran on a freshly rebuilt
stack, in a browser for the console parts (see the PROGRESS log and the metrics table). A full timed run with both of us presenting is
still open, so S2 stays unticked.

## Before the demo

The day before, in Rohit's Learner Lab account (the shared demo stack, D19):

1. Start the Learner Lab and confirm `aws sts get-caller-identity`. Credentials last a few hours, so start the
   session about an hour before presenting, not earlier.
2. `make secrets`, then `terraform -chdir=infra/terraform apply -var enable_api=false` for the base stack and its
   ECR repositories.
3. `make images` so the real images are in ECR, then `make apply` with `enable_api = true`,
   `enable_private_workers = true` and `enable_juice_shop = true` in `terraform.tfvars`. The API service waits for a
   healthy task, so its image must be pushed first. After that apply, `scripts/push_images.sh juice juice-proof`
   pushes the Juice Shop images (the base apply created their repositories; the tasks retry until they arrive).
4. Confirm the SNS subscription email so alerts arrive (set `alert_email` first).
5. Point the test repository's webhook at the `webhook_url` output with the secret from `/ush/webhook_secret`.
6. Run `make smoke` (A3) as a health check. Expect one alert email.
7. Run one baseline scan of the demo project so the dashboard has history and a trend to show.
8. Prepare, do not merge: a branch in the test repository that adds the SQL injection from `tests/fixtures`, and
   a second commit that fixes it.
9. Pentest: once the Juice Shop task runs, `scripts/juice_backend.sh` points the facade at it (D26). Never skip this
   on a rebuilt stack: the address file from the last session survives `make destroy`. Then register the
   facade's private IP as a target and verify it (runbook, Juice Shop section).
10. Open the tabs: the dashboard (`dashboard_url`), the test repository's pull requests, the alert inbox, the
    CloudWatch log groups, and a terminal in the repository.
11. Keep a screen recording of a full successful run as the fallback for any live step.

### Rebuild notes (2026-12-03, from an empty account)

* `make apply` stops to ask for approval. To run it unattended use `terraform -chdir=infra/terraform apply -auto-approve`.
* After `scripts/juice_backend.sh`, ECS replaces the facade task. Wait until `ush_juice_proof` shows one running task, then read its
  IP and register that. Verifying during the swap returned "could not fetch the verification file" until the old task stopped.
* Publish the ownership proof with `aws s3api put-object ... --server-side-encryption AES256 --expected-bucket-owner <account>`.
  `aws s3 cp` has no owner flag.
* The first scan after the endpoints come up is slow (98 s against 37 s for the next). Run one warm-up scan before presenting.
* Point the test repository's webhook at the new `webhook_url` after every rebuild (the URL changes), with the secret from
  `/ush/webhook_secret`, and confirm the subscription email for `alert_email`; a new stack sends a new confirmation.
* A branch fails the gate only the first time it is scanned. The second scan finds the SQL injection OPEN, not NEW (D2, D3), so
  the status passes. Use a branch that has never been scanned, or a fresh stack, for each run of segment 3.
* Build from a commit that includes #51. Before it, the webhook Lambda's responses reached GitHub as 502; the scan still started and
  the status still posted, but the repository's delivery log showed red.
* The console shows one console error, a 404 for `/favicon.ico`. It is cosmetic.

## Run of show (about 10 minutes)

| # | Time | Who | What we show | Proves | Depends on |
|---|---|---|---|---|---|
| 1 | 1:00 | Rohit | The problem and the architecture (updated slide 3: VPC, private workers, queue, Lambdas) | Context | S5 |
| 2 | 2:00 | Allen | Dashboard: upload a zip with a seeded SQL injection, start the scan, watch it move from `QUEUED` to `RUNNING` to `COMPLETED`, open the finding and the SARIF link | Complete demo item 01; submit to running scan within 60 s | B1, B4, A13 |
| 3 | 2:00 | Rohit | Open the prepared pull request: the `ush/sast` status fails with a summary comment and an alert email arrives. Push the fix: the status passes | Item 02; PR to status within 5 min; scan to email within 1 min | A6, A12, B1 |
| 4 | 1:00 | Allen | Rescan unchanged code: zero NEW. Suppress one finding with a reason. Show the trend view | Item 03; zero new findings on unchanged code | B4 |
| 5 | 1:30 | Allen | Pentest against our private Juice Shop: target registration and ownership token, then ZAP findings | Owned targets only; seeded detection rate | B2, B5, D13 |
| 6 | 1:00 | Rohit | A scan that crashes: `scripts/trace_job.sh` follows it from the job record to the stopped task and the reaper's error report, and the job ends `FAILED` with an email | Every scan ends; tracing by job ID | A7, A8 |
| 7 | 1:00 | Rohit | Security posture: the threat model table and `make test` with a test per STRIDE row; the SAST task in a private subnet with no internet route | Item 04 | S1, A9 |
| 8 | 0:30 | Rohit | One command deploy (`make apply`) and the measured monthly cost | Item 05 | S4 |

Segment 6 uses a job prepared before the demo: push the fake worker with `FAKE_MODE=crash`, start one scan, then
put the real image back (runbook, "Fake worker end to end"). Waiting for a live crash takes too long on stage.

## Metrics to quote

Measure these during rehearsal and fill in the last column. Quote only numbers we measured.

| Metric | Target | How we measure it | Measured |
|---|---|---|---|
| Submit to running scan container | 60 s or less | `trace_job.sh`: job `created_at` to the task's start | 17 to 30 s over 7 scans (November 11; image pull 4 to 9 s); December 3, rebuilt stack: the job was RUNNING 2 s after submit, a SAST scan took 98 s cold and 37 s warm in total, a pentest 136 s |
| PR opened to posted SAST status | 5 min or less | GitHub PR timeline | 1 min 10 s, 3 min 23 s and 4 min 13 s on three PRs (December 3, `all3n2601/ush-pr-gate-test`, public workers, no Juice Shop); the slower two are close to the limit; December 3, rebuilt stack with private workers: 40 s for the first delivery (failing status, 1 new high severity finding), then 44, 50 and 39 s on three reopened PRs, which passed because their branches had already been scanned |
| Scan jobs completed in testing, none lost | 95 percent or more | `make load` outcomes and lost jobs | 60 of 60 over three runs, none lost (November 19) |
| API p95 during a burst of 20 scans | 300 ms or less | `make load` | Not met: about 1.5 s on 0.5 vCPU; 474 and 521 ms on 1 vCPU (November 20, D25) and 543 ms (December 1), 60 of 60 scans completed over the three runs. With the asynchronous start (D27, #39), December 3: 956 ms on the first burst after a deploy, then 483 and 478 ms warm, 20 of 20 completed each time. Not met. The load balancer's own response time for the burst was about 365 ms at p95, so the API is above 300 ms by itself (the rest is this laptop and the network). Rebuilt stack, December 3: 877 ms on the first burst after the deploy, then 574 ms, 20 of 20 completed both times. Still not met |
| Seeded vulnerabilities detected | 70 percent or more | B5 benchmark script | SAST: 12 of 21 (57 percent) with the original rules (December 1); 21 of 21 after the rule fix (December 2), but on the seeds those rules were written against, so not an independent rate. Pentest half not measured; on the deployed API (December 3) the same zip gave 21 of 21 again, 22 findings (one extra XSS finding on the seeded eval line, a different CWE from the seed), rescan 0 NEW and 22 OPEN |
| New findings on unchanged code | 0 | `make smoke` second run, segment 4 | 0 (`make smoke`, and a real SAST rescan with `enqueue_scan.py`, November 11); B5 benchmark rescan 0 NEW (December 1 and 2); December 3 on AWS: SAST rescan 0 NEW (1 OPEN), pentest rescan 0 NEW (11 OPEN), benchmark rescan 0 NEW (22 OPEN), `make smoke` second run 0 NEW |
| Finished scan to alert email | 1 min or less | job `updated_at` to the email time | 43 s or less: scan completed 22:38:16.8 UTC, email in the same minute (December 1) |

## If something goes wrong live

* **Credentials expire:** switch to the recording; do not refresh credentials on stage.
* **The webhook is slow or missed:** GitHub does not retry on its own; redeliver from the repository's webhook
  settings, or show the recording of segment 3.
* **The first scan is slow:** a cold Fargate pull can take a minute; talk through the pipeline diagram while it runs.
* **The dashboard does not load:** the API answers 503 without its key; check `make secrets` ran before the apply.

## After the demo

`make destroy`. The state bucket stays (D19).
