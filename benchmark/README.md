# Benchmark (task B5)

Owner: Allen (Track B). The SAST half below was built by Rohit with Claude on 2026-12-01, with Rohit's approval,
to measure the proposal's detection target before Milestone 2. The pentest half (Juice Shop) is still open.

## SAST detection rate

`seeded_app/` holds 21 seeded issues in Python, JavaScript, Java and a settings file. Each vulnerable line ends
with a `USH-SEED: <id>` marker, and `expected.json` is the answer key (file, CWE, and whether the bundled rules
cover that class of issue). Fourteen seeds are in the rules' scope; seven common issues (pickle, path traversal,
SSRF, weak hashing, XSS, open redirect, Java command injection) are not, so the rate is not circular.

```bash
docker build -f workers/sast/Dockerfile -t ush-sast:bench .
python benchmark/sast_benchmark.py --image ush-sast:bench --out benchmark/results.json
```

The script zips the seeded app, runs the real worker image exactly as `tests/test_sast_image.py` does (read-only,
no network, only `/scratch` writable), and counts a seed as detected when a finding names its file and a line within
one line of its marker. Rule names are ignored when matching. It then scans the same zip again and runs the
processor's lifecycle diff, which must show zero NEW findings. The hardcoded credentials are synthetic values
rendered at run time from `settings.py.tmpl`, so no secret-shaped string is committed.

Code is scanned as data. Nothing in `seeded_app/` is imported, built or run, and it is outside the Ruff and Pyright
paths on purpose.

## Result, 2026-12-01

Local run, arm64 build of `workers/sast/Dockerfile` from `main`, Semgrep 1.183.0 and Gitleaks 8.30.1
(`results.json`). The detection rules and scanners are the same ones the Fargate image runs.

| | Seeds | Detected | Rate |
|---|---|---|---|
| All | 21 | 12 | **57%** (target 70%, not met) |
| In the rules' scope | 14 | 12 | 86% |
| Outside the rules' scope | 7 | 0 | 0% |

* Rescan of unchanged code: **0 NEW** (target 0, met). No finding fell outside the seeded lines.
* Both misses in scope are Python command injection. The rule's taint sources include `request.form.get(...)` but
  not `request.form[...]`, which the seeded code uses; `ush.python.sql-injection` has the same gap.
* Reaching 70% needs new rules, not tuning: even with every in-scope seed found, 14 of 21 is 67%.
