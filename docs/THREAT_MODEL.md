# Threat model and test status

Uploads and webhooks are hostile. Submitted code is analyzed, never executed.

| ID | STRIDE | Threat | Mitigation in code | Test | Status |
|---|---|---|---|---|---|
| T1 | Spoofing | Forged webhook starts scans or fakes results; unauthenticated calls to the REST API | `ush_core/webhook.py`, token in SSM; API key compared in constant time and failing closed (`services/api/app/deps.py`) | `tests/test_webhook.py`, `tests/test_webhook_lambda.py`, `tests/test_api_auth.py` | Done. Known gap: the ALB is plain HTTP (D5), so a captured delivery can be replayed; the webhook maps each GitHub delivery ID to one job, so a replay makes no new scan |
| T2 | Tampering | Zip slip overwrites files | `ush_core/safe_zip.py` rejects absolute, `../` and symlink members; S3 versioning | `tests/test_safe_zip.py` | Done |
| T3 | Repudiation | No record of who scanned what | requester, commit SHA, timestamps on every job; CloudWatch logs | none yet | Todo: test that every job item has requester and timestamps |
| T4 | Information disclosure | Source or reports leak | private SSE bucket, public access block, 15 min links, uploads expire in 7 days, Gitleaks secrets dropped | `test_gitleaks_never_keeps_secret` | Partly done: add a Terraform check for the public access block |
| T5 | Denial of service | Zip bombs or request floods | size, count and ratio limits plus streaming checks; SQS buffer, concurrency cap, task timeouts | `tests/test_safe_zip.py` | Zip part done. Todo: flood test in A8 |
| T6 | Elevation of privilege | Scanner escape or scanning someone else's server | non root, read only containers, SAST egress limits; target URL check blocks private and metadata addresses, except our own private subnets when allowlisted (D13); ownership token | `tests/test_targets.py` | URL part done. Todo: container config test (task definition has `readonlyRootFilesystem` and a non root user) |

Rule: every mitigation needs a test before the demo.
