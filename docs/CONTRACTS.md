# Contracts between tracks

These are the only places Track A and Track B touch. Change one only after both teammates agree, then note it in the PROGRESS session log. Code that implements each contract is linked.

## C1 Worker task

Launched by the dispatcher with ECS RunTask. One task per scan type per job.

| Env var | SAST | Pentest |
|---|---|---|
| `JOB_ID` | yes | yes |
| `SCAN_TYPE` | `sast` | `pentest` |
| `BUCKET` | yes | yes |
| `REPORT_KEY` | `reports/{job_id}/sast.raw.json` | `reports/{job_id}/pentest.raw.json` |
| `SOURCE_KEY` | `uploads/{job_id}/source.zip` | not set |
| `TARGET_URL` | not set | verified base URL |
| `SCAN_TIMEOUT_SECONDS` | `600` | `1800` |
| `PENTEST_ALLOWED_NETWORKS` | not set | our private subnet CIDRs, comma separated (D13) |

Rules for every worker:

* Runs as a non root user with a read only root filesystem. The only writable path is `/scratch` (create it in the Dockerfile owned by the image user).
* Never executes or installs submitted code. Extract with `ush_core.safe_zip.safe_extract_or_clean`.
* Always writes exactly one envelope to `REPORT_KEY`, with `error` set if anything failed. Writing the file is what triggers the processor. Use `IfNoneMatch="*"` to preserve an existing worker or reaper report (D16); retry only conditional conflicts with a bound.
* Exits 0 after writing the envelope, even when the envelope carries an error. Exits 1 only when the envelope itself cannot be written; the reaper then ends the scan.
* Stops scanning before `SCAN_TIMEOUT_SECONDS` and writes an envelope with `error` set. The reaper stops a task that overruns it by 5 minutes and writes the error envelope itself (D16).
* A report that arrives after its scan is `COMPLETED` or `FAILED` is ignored.
* SAST has no internet at scan time (D4). Bake rules and binaries into the image.
* Pentest calls `validate_target_url(TARGET_URL, allowed_networks=parse_allowed_networks(PENTEST_ALLOWED_NETWORKS))` again before scanning.

## C2 SQS scan message

Sent by the API (`services/api/app/store.py: enqueue`) and the webhook Lambda, both built with `ush_core.jobs.scan_message`, read by the dispatcher.

```json
{"job_id": "uuid", "scan_types": ["sast", "pentest"],
 "source_key": "uploads/uuid/source.zip", "target_url": "http://1.2.3.4:3000",
 "deferrals": 0}
```

`source_key` only when SAST is requested, `target_url` only for Pentest, `deferrals` is added by the dispatcher.

## C3 Raw report envelope

Built with `ush_core.envelope.build_envelope`, read by `ush_core.normalize.parse_envelope`.

```json
{
  "schema": "ush.raw/v1",
  "job_id": "uuid",
  "scan_type": "sast",
  "started_at": "2026-10-22T18:00:00+00:00",
  "finished_at": "2026-10-22T18:02:10+00:00",
  "reports": [
    {"tool": "semgrep", "tool_version": "1.x", "output": {"results": []}},
    {"tool": "gitleaks", "tool_version": "8.x", "output": []}
  ],
  "error": "only present on failure"
}
```

`tool` must have a parser registered in `normalize.PARSERS`. Supported now: `semgrep` (native `--json`), `gitleaks` (JSON report), `zap` (traditional JSON report).

B1 includes `tool_version` for each tool. SAST adapters retain the native finding structures but omit source lines, metavariables, matches and secret values before uploading. Semgrep's `extra.lines` carries `sha256:<digest>` of the whitespace normalized flagged lines instead (Semgrep OSS itself reports `requires login`), so each finding keeps a distinct fingerprint (D9) without source text. Findings use source-relative file paths. Tool failures or incomplete reports produce an error envelope, never an empty clean result.

B2 emits traditional-compatible ZAP fields from the native alert API with `tool_version`. It retains plugin/name/risk/CWE, method and same-origin path only, omitting query values, evidence, request/response data and parameter values before upload.

## C4 DynamoDB tables

**ush_jobs** (key `job_id`, index `by_project_branch` on `project_branch` + `created_at`)

| Field | Meaning |
|---|---|
| `project`, `branch`, `project_branch` | `project_branch` is `"{project}#{branch}"`. For GitHub jobs `project` is `owner/repo`. |
| `base_branch` | PR base branch, used as the lifecycle baseline fallback |
| `source` | `github` or `dashboard` |
| `requester`, `commit_sha`, `repo`, `pr_number` | audit trail and PR status target |
| `status` | `AWAITING_UPLOAD`, `FETCHING_SOURCE`, `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED` |
| `scan_status` | map, per scan type: `QUEUED`, `STARTING` (claimed by the dispatcher, task being started), `RUNNING`, `COMPLETED`, `FAILED` |
| `results` | map, per scan type: `counts`, `gate_passed`, `blocking`, `sarif_key` |
| `task_arns`, `started_at`, `errors` | maps per scan type; `started_at` is set when the dispatcher claims the scan |
| `created_at`, `updated_at` | ISO 8601 UTC |

**ush_findings** (key `project_branch` + `fingerprint`): current state per finding. Fields: `scan_type`, `status`, `severity`, `finding` (full Finding dict), `first_seen`, `last_seen`, `fixed_at`, `last_job_id`, and when suppressed `suppressed_reason`, `suppressed_by`, `suppressed_at`.

**ush_targets** (key `target_id`): `base_url`, `owner`, `token`, `verified`, `created_at`, `verified_at`.

## C5 S3 layout (one private bucket, SSE, versioned)

```text
targets/juice-shop-verification.txt   current public ownership proof for the owned practice target
uploads/{job_id}/source.zip           deleted after 7 days
reports/{job_id}/{type}.raw.json      written by workers, triggers the processor
reports/{job_id}/{type}.sarif.json    written by the processor
```

## C6 REST API for the dashboard

All `/api` routes need header `X-API-Key`. A missing or wrong key gets 401. If the API has no key configured (no `API_KEY_PARAM`, and no `API_KEY` for a local run), every `/api` route returns 503. `/health` and `/webhooks/github` do not use the key.

| Method and path | Purpose |
|---|---|
| `GET /health` | ALB health check |
| `POST /api/scans` | body `project, branch, scan_types, target_id?, requester` (`requester` must not be blank; 422 otherwise). Returns `job_id` and, for SAST, a presigned POST (`upload.url`, `upload.fields`) valid 15 min |
| `POST /api/scans/{id}/start` | after the browser upload; checks the upload exists (400 if not, 409 if already started) and queues the job at once. The SAST worker checks the archive; an unsafe one ends the job `FAILED` with `errors.sast` "Source archive failed safety validation" (D27) |
| `GET /api/scans/{id}` | job item plus `report_links` (expire in 15 min) |
| `GET /api/scans?project=&branch=` | recent jobs, newest first (trends come from `results.counts`) |
| `GET /api/projects` | `[{project, branches}]`: each project with a job, and the branches it was scanned on, both sorted. Reads at most 10,000 jobs. Cached 15 s per API task; the task's own writes clear it, so with more than one task another task can be up to 15 s behind |
| `GET /api/findings?project=&branch=&status=` | findings for a branch |
| `POST /api/findings/suppress` | body `project, branch, fingerprint, reason, requester` (`requester` must not be blank; 422 otherwise) |
| `POST /api/targets` | body `base_url, owner`. A target in our private subnets (D13) must be an IP address, not a name. Returns `target_id`, `token` and where to serve it |
| `GET /api/targets` | `[{target_id, base_url, owner, verified, created_at, verified_at?}]`, newest first. Never the `token`. Reads at most 10,000 targets |
| `POST /api/targets/{id}/verify` | fetches `/.well-known/ush-verification.txt` from the target host |
| `POST /webhooks/github` | GitHub only, HMAC signed. Served by the webhook Lambda, not the API (D18) |
