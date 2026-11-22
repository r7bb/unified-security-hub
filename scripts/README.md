# Scripts

| Script | Makefile target | What it does |
|---|---|---|
| `build_lambdas.sh` | `make build` | Copies each Lambda handler and `core/ush_core` into `build/<name>/` |
| `push_images.sh` | `make images` | Builds and pushes the SAST, Pentest, API, and web console images to ECR. `push_images.sh fake` pushes the fake worker as the SAST image (A4, A7) |
| `bootstrap_state.sh` | `make state`, run by `make init` | Creates this account's state and artifacts buckets if missing (D19, D24) |
| `enqueue_scan.py` | | A4, A7, A11: queues one SAST scan without the API and watches it to an end state |
| `trace_job.sh` | | Follows one job through tables, tasks, S3 and logs |
| `smoke_processor.py` | `make smoke` | A3: processor smoke test against the deployed stack |
| `create_secrets.sh` | `make secrets` | Writes the webhook secret, API key, and GitHub token to SSM |
| `load_test.py` | `make load URL=...` | A8: a burst of 20 SAST scans through the API; passes at burst p95 300 ms or less, no errors, no lost jobs, 95 percent complete |

Run them from the repository root. `build/` is gitignored. The Lambda build
must stay in sync with `infra/terraform/lambda.tf`, which zips those directories.
