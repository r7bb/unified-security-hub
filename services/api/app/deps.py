"""API authentication. One shared key (docs/DECISIONS.md D6), compared in constant time, failing closed."""

import hmac

from fastapi import Header, HTTPException

from .config import secret, settings


def _expected_key() -> str:
    """The key from SSM on AWS, or `API_KEY` for a local run. Empty means no key is configured."""
    if settings.api_key_param:
        return secret(settings.api_key_param)
    return settings.api_key


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = _expected_key()
    if not expected:
        raise HTTPException(status_code=503, detail="API key not configured")
    if x_api_key is None or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid API key")
