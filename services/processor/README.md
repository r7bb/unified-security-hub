# Processor

Lambda. An S3 event on `reports/{job_id}/{scan_type}.raw.json` starts it. It
parses the envelope, fingerprints findings, diffs them with the last scan,
writes DynamoDB, posts the GitHub check, and publishes SNS when the gate fails.

Contracts: `docs/CONTRACTS.md` (C3 raw envelope, C4 tables). Gate behavior is
`ush_core.lifecycle`, not a second copy in this handler.

The GitHub token is read from SSM. The handler must stay correct when the same
S3 event is delivered twice.
