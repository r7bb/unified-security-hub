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

## Result before the rule fix, 2026-12-01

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

## Result after the rule fix, 2026-12-02

Allen (with Claude) extended `workers/sast/rules/semgrep.yml` from nine to 16 rules and reran the same image build
(`results.json`).

| | Seeds | Detected | Rate |
|---|---|---|---|
| All | 21 | 21 | 100% (the 70% target is met on these seeds only; see the limit below) |
| Seeds the original nine rules covered | 14 | 14 | 100% |
| Seeds the original nine rules did not cover | 7 | 7 | 100% (rules written with these seeds in view) |

* The Python taint rules now accept `request.form[...]`, `request.json[...]` and `request.data` as sources, which
  fixes both earlier in-scope misses.
* Seven rules are new: pickle, weak hash (MD5 and SHA-1), path traversal, SSRF, JavaScript XSS, JavaScript open
  redirect and Java command injection. Review found they raised HIGH on safe code, which would fail the PR gate, so
  they now use taint mode or sanitizers: pickle needs request data; `usedforsecurity=False` hashes are skipped;
  `secure_filename` and `os.path.basename` sanitize paths; `Number`, `parseInt` and `parseFloat` sanitize XSS; object
  bodies passed to `res.send` and lookups in a fixed map before `res.redirect` are not flagged.
* Rescan of unchanged code: **0 NEW**.
* Since 2026-12-02 (Allen's review of #34) a finding scores a seed only if it also carries the seed's CWE, so a
  different issue on a seeded line no longer counts. The rate is unchanged at 21 of 21. One finding now matches no
  seed: `ush.javascript.xss` on the `js-eval` line, `res.send(String(eval(req.body.expression)))`, which does
  write request-derived output into the response, so it is a real second issue rather than a false positive.
* The Python taint sources use `request.data` and `flask.request.data`, not any `.data` attribute, so
  `pickle.loads(msg.data)` on an internal object is not flagged (checked in `tests/test_sast_image.py`).
* `in_rule_scope` in `expected.json` still records the pre-fix scope so the out-of-scope split stays visible.
* `tests/test_sast_image.py` now checks safe pickle, MD5 ETag, sanitized path, JSON `res.send` and mapped redirect
  code, so these false positives are caught from now on. Scanning this repo's own `core/`, `services/`, `scripts/`
  and dashboard code gives 0 findings.

Limit: **21 of 21 is the rate on the seeds the rules were written against, not an independent detection rate.** The
safe samples above are five patterns, not a false-positive rate. A held-out number needs new seeds written without
looking at the rules, or the Juice Shop half of B5.
