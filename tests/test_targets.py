"""Threat test: unauthorized or internal pentest targets (docs/THREAT_MODEL.md T6)."""

import pytest

from ush_core.targets import UnsafeTargetError, validate_target_url, verification_url


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:3000",
    "http://169.254.169.254/latest/meta-data",
    "http://10.0.0.5",
    "http://[::1]/",
    "ftp://93.184.216.34",
    "http://user:pass@93.184.216.34",
])
def test_unsafe_targets_rejected(url):
    with pytest.raises(UnsafeTargetError):
        validate_target_url(url)


def test_public_ip_accepted():
    assert validate_target_url("http://93.184.216.34:3000/api/") == "http://93.184.216.34:3000/api"


def test_private_allowed_only_when_explicit():
    assert validate_target_url("http://127.0.0.1:3000", allow_private=True) == "http://127.0.0.1:3000"


def test_token_file_at_host_root():
    assert verification_url("http://93.184.216.34:3000/api") == \
        "http://93.184.216.34:3000/.well-known/ush-verification.txt"
