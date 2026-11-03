# Fake worker

Track A (Rohit, tasks A4 and A7). A stand in for the SAST scanner that proves
the pipeline before the real scanner exists. It follows the worker contract
(`docs/CONTRACTS.md` C1, C3): non root, read only root filesystem, one report
written with `IfNoneMatch` so it never replaces the reaper's error report.

`FAKE_MODE` is baked in at build time:

| Mode | Behaviour | Used for |
|---|---|---|
| `report` (default) | Writes the Semgrep sample from `tests/fixtures/semgrep.json`, exits 0 | A4: job reaches `COMPLETED` |
| `crash` | Exits 1 without a report | A7: the reaper fails the scan |
| `hang` | Sleeps ten times past `SCAN_TIMEOUT_SECONDS` | A7: the reaper stops the task |

```bash
scripts/push_images.sh fake                    # pushes as ush/sast:latest
FAKE_MODE=crash scripts/push_images.sh fake    # or hang
scripts/push_images.sh sast                    # put the real scanner back
```
