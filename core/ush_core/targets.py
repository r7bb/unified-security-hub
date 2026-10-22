"""Pentest target safety (STRIDE: Elevation of privilege, SSRF).

A target must be registered, pass this URL check, and prove ownership with a
token file before any pentest runs against it. The pentest worker repeats the
check right before scanning to limit DNS rebinding.
"""

import ipaddress
import secrets
import socket
from urllib.parse import urlparse

VERIFY_PATH = "/.well-known/ush-verification.txt"


class UnsafeTargetError(ValueError):
    pass


def new_verification_token() -> str:
    return "ush-" + secrets.token_urlsafe(24)


def _addresses(host: str) -> list[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
    except socket.gaierror as exc:
        raise UnsafeTargetError(f"cannot resolve host {host!r}") from exc


def validate_target_url(url: str, allow_private: bool = False) -> str:
    """Return a normalized base URL or raise UnsafeTargetError."""
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https"):
        raise UnsafeTargetError("target must use http or https")
    if not p.hostname:
        raise UnsafeTargetError("target has no host")
    if p.username or p.password:
        raise UnsafeTargetError("credentials in the URL are not allowed")
    if not allow_private:
        for addr in _addresses(p.hostname):
            ip = ipaddress.ip_address(addr.split("%", 1)[0])
            if not ip.is_global:
                raise UnsafeTargetError(f"{p.hostname} resolves to a non public address")
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme}://{p.hostname}{port}{p.path.rstrip('/')}"


def verification_url(base_url: str) -> str:
    """The token file always lives at the host root, whatever the base path."""
    p = urlparse(base_url)
    return f"{p.scheme}://{p.netloc}{VERIFY_PATH}"
