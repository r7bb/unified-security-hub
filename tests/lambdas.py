"""Load a Lambda's handler.py under its own module name for tests.

Every Lambda in services/ is a plain `handler.py` that reads its environment and creates boto3 clients at import,
so tests set the environment first and load a fresh copy each time.
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

SERVICES = Path(__file__).resolve().parents[1] / "services"


def load_lambda(name: str, env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Any:  # tests swap module level clients for fakes
    # Fake credentials so a test that forgets mock_aws can never reach a real account.
    for key, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                       "AWS_SECRET_ACCESS_KEY": "testing", "AWS_SESSION_TOKEN": "testing"}.items():
        monkeypatch.setenv(key, value)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.syspath_prepend(str(SERVICES / name))
    spec = importlib.util.spec_from_file_location(f"{name}_handler", SERVICES / name / "handler.py")
    assert spec and spec.loader, f"no handler.py in services/{name}"
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module
