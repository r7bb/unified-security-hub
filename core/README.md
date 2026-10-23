# Shared library

`ush_core` is pure Python. It does not call AWS. Both tracks import it.

| Module | Responsibility |
|---|---|
| `safe_zip.py` | Reject zip slip and zip bombs before extraction |
| `webhook.py` | GitHub HMAC-SHA256 verification |
| `fingerprint.py` | Stable finding identity |
| `normalize.py` | Scanner output to findings and SARIF 2.1.0 |
| `lifecycle.py` | NEW, OPEN, FIXED, REGRESSED, SUPPRESSED, and the PR gate |
| `targets.py` | Pentest URL safety and ownership tokens |
| `envelope.py` | Raw report shape the workers write |
| `severity.py` | One severity scale |
| `models.py` | Shared data types |

Tests live in `tests/` and put `core/` on `PYTHONPATH` via `pyproject.toml`.
Lambdas and images receive a copy of this package from
`scripts/build_lambdas.sh` and the worker Dockerfiles. Keep the package
importable as `ush_core` with no parent-package install.
