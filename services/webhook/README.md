# Webhook

Lambda behind the ALB at `/webhooks/*` (`docs/DECISIONS.md` D18), so pull
request scans and the PR gate keep working when the API service is down.

* **ALB request:** checks the GitHub HMAC signature on the raw body
  (`ush_core.webhook`), creates a `FETCHING_SOURCE` job for `opened`,
  `synchronize` and `reopened` pull requests, invokes itself asynchronously,
  and answers 202 within GitHub's 10 second limit.
* **Async fetch:** downloads the commit zip with the GitHub token from SSM,
  stops at `MAX_SOURCE_BYTES` (50 MB), checks it with `ush_core.safe_zip`,
  uploads it to `uploads/{job_id}/source.zip` and queues the scan (C2). If any
  step fails it writes an error report, so the processor fails the scan and
  the PR gets a failing status.

The function always exists; its ALB target group and rule exist only when
`enable_api` is true. In GitHub, point the webhook at
`http://<alb dns>/webhooks/github` with the secret from `/ush/webhook_secret`.
