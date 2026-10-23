# Tests

Unit and threat tests for `ush_core`. `pyproject.toml` puts `core/` on
`PYTHONPATH` and collects this directory.

| File | Covers |
|---|---|
| `test_safe_zip.py` | Zip slip and zip bomb rejection (T2, T5) |
| `test_webhook.py` | HMAC verification (T1) |
| `test_targets.py` | Target URL and ownership checks (T6) |
| `test_fingerprint.py` | Stable finding identity |
| `test_normalize.py` | Scanner output, SARIF, secret redaction (T4) |
| `test_lifecycle.py` | Status transitions and the pull-request gate |
| `test_envelope.py` | Raw report shape |

```bash
make test
```

These tests do not call AWS. Service and container checks belong next to the
component that owns them, and they use fakes rather than a live account.
