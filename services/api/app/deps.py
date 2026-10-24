"""API authentication. One shared key from SSM (docs/DECISIONS.md D6)."""

from fastapi import Header, HTTPException

from .config import secret, settings


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = secret(settings.api_key_param) if settings.api_key_param else ""
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="invalid API key")
