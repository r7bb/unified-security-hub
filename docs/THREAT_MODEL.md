# Threat model and test status

Uploads and webhooks are hostile. Submitted code is analyzed, never executed.

| ID | STRIDE | Threat | Mitigation in code | Test | Status |
|---|---|---|---|---|---|
| T1 | Spoofing | Forged webhook starts scans or fakes results; unauthenticated calls to the REST API | `ush_core/webhook.py`, token in SSM; API key compared in constant time and failing closed (`services/api/app/deps.py`) | `tests/test_webhook.py`, `tests/test_webhook_lambda.py`, `tests/test_api_auth.py` | Done. Known gap: the ALB is plain HTTP (D5), so a captured delivery can be replayed; the webhook maps each GitHub delivery ID to one job, so a replay makes no new scan |
| T2 | Tampering | Zip slip overwrites files | `ush_core/safe_zip.py` rejects absolute, `../` and symlink members, in the SAST worker before any scanner runs (D27) and in the webhook Lambda; S3 versioning | `tests/test_safe_zip.py`, `tests/test_sast_worker.py` (`test_hostile_archive_is_rejected_before_scanners_and_its_name_is_not_disclosed`), `tests/test_processor_states.py` (`test_an_error_report_fails_an_unfinished_scan_and_alerts`) | Done |
| T3 | Repudiation | No record of who scanned what | requester, commit SHA, timestamps on every job; CloudWatch logs | `tests/test_jobs.py` (`test_t3_*`), `tests/test_api_findings.py` (`test_t3_*`) | Done: a job without a requester or creation time cannot be created; the API rejects a blank requester on scans and suppressions with the same rule; the webhook rejects a pull request without an author |
| T4 | Information disclosure | Source or reports leak | private SSE bucket, public access block, 15 min links, uploads expire in 7 days, Gitleaks secrets dropped | `test_gitleaks_never_keeps_secret`, `tests/test_threat_posture.py` (`test_t4_*`) | Done: Terraform checks for the public access block, encryption, versioning, upload expiry and 15 minute links |
| T5 | Denial of service | Zip bombs or request floods | size, count and ratio limits plus streaming checks; SQS buffer, concurrency cap, task timeouts | `tests/test_safe_zip.py`; `scripts/load_test.py` for floods (PR #16) | Zip part done. Flood: the A8 load test exists; run it on AWS to close this row |
| T6 | Elevation of privilege | Scanner escape or scanning someone else's server | non root, read only containers, SAST egress limits; target URL check blocks metadata and private addresses outside our allowlisted subnets (D13); ownership token | `tests/test_targets.py`, `tests/test_threat_posture.py` (`test_t6_*`) | Done: worker task definitions have a read only root, only `/scratch` writable, a non root user, and every worker image ends as a non root user |

Rule: every mitigation needs a test before the demo.
