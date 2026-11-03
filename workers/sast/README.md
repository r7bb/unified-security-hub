# SAST worker

Owner: Allen, task B1. We build this scanner worker (D12, D22); no course
scanner code is required. It runs Semgrep 1.183.0 and Gitleaks 8.30.1 with
bundled offline rules and emits the existing C3 envelope.

## Build and verify locally

From the repository root, with the development requirements installed:

```bash
# Deployment architecture used by Fargate:
docker build --platform linux/amd64 -f workers/sast/Dockerfile -t ush-sast:b1 .
USH_SAST_IMAGE=ush-sast:b1 python -m pytest -q tests/test_sast_image.py

# Fast lifecycle and report-validation checks, without Docker or AWS:
python -m pytest -q tests/test_sast_worker.py
```

The opt-in image suite runs the production worker and real scanner binaries as
UID 10001, with `--read-only`, `--network none`, dropped capabilities and only
`/scratch` writable. A trusted harness supplies a source zip through a fake S3
boundary and captures the envelope; no scanner is mocked and no AWS is called.
The suite checks nine seeded code findings, safe parameterized queries, ignored
upload-supplied suppressions, generated synthetic-secret redaction, stable
fingerprints on rescan, and hostile zip rejection. It also checks that uploaded
source was not executed. Without `USH_SAST_IMAGE`, these five container tests
are explicitly skipped. Image validation has passed on amd64 and arm64.

## Detection and rule ownership

The nine project-owned rules cover selected Python, JavaScript/TypeScript and
Java request-derived SQL/shell commands, dynamic evaluation, unsafe Python YAML
loaders and disabled Python TLS verification. Gitleaks uses its embedded default
secret rules. This initial rule pack is not exhaustive: taint analysis is local
and supported patterns/languages are bounded. The B5 benchmark remains open.

Only `/rules/semgrep.yml`, `/rules/gitleaks.toml` and the trusted empty Gitleaks
ignore file control scans. Uploaded `.semgrepignore`, `.gitignore`, Gitleaks
config/ignore files and inline suppression comments cannot select scanner policy.
Gitleaks also implicitly loads a source-root ignore file, so the worker scans
that file under a temporary ordinary filename and restores its name afterward.
Its contents remain scanned and findings retain the original filename.
Suppression is a recorded API finding action. Tool versions, Semgrep rules and
Gitleaks binaries are baked in; telemetry and version checks are disabled.

The Python base is pinned by digest, scanner/SDK versions are pinned, and the
Gitleaks release binary is checksum-verified for amd64 and arm64. Transitive
Python dependencies follow upstream constraints. Tool upgrades must rerun image
acceptance, particularly Semgrep's pinned internal ignore-control flag.

## Worker lifecycle and report safety

The worker downloads and safely extracts a source zip under `/scratch` and
analyzes it. Submitted code is never executed, imported, built or installed.

* `SCAN_TIMEOUT_SECONDS` is one deadline for download, extraction and both tools
  (default 600 seconds). A timeout kills the scanner process group and writes an
  error envelope. The Linux Fargate entrypoint runs on the main thread so it can
  use the process timer.
* Scanner failures, incomplete reports and invalid finding locations are failures,
  never empty clean scans. Findings use source-relative paths for stable IDs.
* Reports contain tool/version, rule, message, severity/CWE, relative file and line
  metadata. Source lines, metavariables, matches and secret values are removed
  before S3; exception text and scanner output are excluded from logs/errors.
* Report uploads use `IfNoneMatch="*"`, preserving an existing worker or reaper
  report. Only S3 conditional-write conflicts are retried, at most three attempts
  with the same payload. Other upload errors exit nonzero so the reaper can act.
* `HOME`, temporary files and caches use `/scratch`; the root stays read-only.

## Deploy handoff

B1's local acceptance is complete. No AWS resources were deployed. B3 still
requires image push and a real pipeline run after A2. On an ARM laptop, the image
push path must select `linux/amd64` for the current Fargate task definition;
`scripts/` belongs to Rohit, so that build-platform follow-up is in PROGRESS.

Sources: [Semgrep CLI](https://docs.semgrep.dev/cli-reference),
[Gitleaks versioned CLI/config](https://github.com/gitleaks/gitleaks/tree/v8.30.1).
