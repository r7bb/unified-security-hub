# Reaper

Lambda. Makes sure every scan ends `COMPLETED` or `FAILED` (`docs/DECISIONS.md` D16).

Two EventBridge triggers from `infra/terraform/reaper.tf`:

* **ECS task stopped** in our cluster. If the scan has no report in S3, the task
  crashed, ran out of memory, never started, or exited without writing one.
* **Every 5 minutes.** Scans past their time box (the task is stopped first),
  scans stuck in `STARTING`, and jobs stuck in `FETCHING_SOURCE`.

In each case the reaper writes the missing report as an error envelope, only if
no report exists (S3 `IfNoneMatch`). The processor then fails the scan through
its normal path, so alerts and the GitHub status work the same as for a worker
error. The reaper never writes job state.

Time boxes come from `var.scan_timeout_seconds` (SAST 600 s, pentest 1800 s),
the same values the dispatcher passes to each worker as `SCAN_TIMEOUT_SECONDS`.
