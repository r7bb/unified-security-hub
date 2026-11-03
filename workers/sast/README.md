# SAST worker

Owner: Allen, task B1. D12 requires the course-provided `sast/` scanner.
That code and its output format are still needed. Semgrep and Gitleaks remain
placeholder adapters; the production Dockerfile is not a finished scanner image.

## Worker lifecycle

The worker downloads and safely extracts a source zip under `/scratch`, analyzes
it, and writes the C3 envelope. Submitted code is never executed or installed.

* `SCAN_TIMEOUT_SECONDS` is one deadline for download, extraction and all scanners
  (default 600 seconds). A timeout kills the scanner process group and writes an
  error envelope. The Linux Fargate entrypoint runs on the main thread so it can
  use the process timer.
* Failure reports use fixed categories, excluding exception text and scanner
  output that could disclose credentials or attacker-controlled filenames.
* Report uploads use `IfNoneMatch="*"`, preserving an existing worker or reaper
  report. Only S3 conditional-write conflicts are retried, at most three attempts
  with the same payload. Other upload errors exit nonzero so the reaper can act.
* The image user is UID 10001. `HOME` and writes use `/scratch`; runtime root
  filesystems must be read-only.

## Verification

```bash
python -m pytest -q tests/test_sast_worker.py
```

Tests use moto or small fakes, and trusted fixture programs for scanner process
cleanup. They do not call AWS or run submitted source. The current fixture suite
checks deadline handling, descendant cleanup, hostile archives, safe error text,
processor-readable envelopes, duplicate reports and conditional-write retries.

A temporary lifecycle-only container also passed with `--read-only`,
`--network none`, UID 10001 and a writable `/scratch` tmpfs. That check used
fixture scanner outputs and a fake object store, not the course scanner.

## Remaining B1 acceptance

Obtain the course scanner, inspect its output, pin its binaries and dependencies,
bake offline rules into the image, and add its parser plus regression fixtures.
Then build from the repository root:

```bash
docker build -f workers/sast/Dockerfile -t ush-sast .
```

Run the real scanner against a sample source zip with a read-only root and verify
that `parse_envelope` reads its report. B1 stays open until this passes.
