# Dispatcher

Lambda. Reads a scan job from SQS and calls ECS `RunTask` for `sast` or
`pentest`. Message shape: `docs/CONTRACTS.md` (C2).

When `max_concurrent_scans` is reached, the handler requeues the job with a
delay and a deferral counter. It does not fail the SQS message, so the three
receives before the dead-letter queue stay available for real `RunTask` errors.

`scripts/build_lambdas.sh` writes `build/dispatcher/`, which Terraform zips.
Environment variables (`CLUSTER`, `QUEUE_URL`, task definitions, subnets,
security groups) come from `infra/terraform`.
