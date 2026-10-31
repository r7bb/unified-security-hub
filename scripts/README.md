# Scripts

| Script | Makefile target | What it does |
|---|---|---|
| `build_lambdas.sh` | `make build` | Copies each Lambda handler and `core/ush_core` into `build/<name>/` |
| `push_images.sh` | `make images` | Builds and pushes the SAST, Pentest, API, and web console images to ECR |
| `create_secrets.sh` | `make secrets` | Writes the webhook secret, API key, and GitHub token to SSM |
| `load_test.py` | `make load URL=...` | A8: a burst of 20 SAST scans through the API; passes at burst p95 300 ms or less, no errors, no lost jobs, 95 percent complete |

Run them from the repository root. `build/` is gitignored. The Lambda build
must stay in sync with `infra/terraform/lambda.tf`, which zips those directories.
