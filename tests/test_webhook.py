"""Threat test: forged webhooks (docs/THREAT_MODEL.md T1)."""

import hashlib
import hmac

from ush_core.webhook import verify_github_signature

SECRET = "s3cret"
BODY = b'{"action":"opened"}'
GOOD = "sha256=" + hmac.new(SECRET.encode(), BODY, hashlib.sha256).hexdigest()


def test_valid_signature():
    assert verify_github_signature(SECRET, BODY, GOOD)


def test_tampered_body():
    assert not verify_github_signature(SECRET, BODY + b" ", GOOD)


def test_wrong_secret():
    assert not verify_github_signature("other", BODY, GOOD)


def test_missing_or_malformed_header():
    assert not verify_github_signature(SECRET, BODY, None)
    assert not verify_github_signature(SECRET, BODY, "sha1=abc")
    assert not verify_github_signature("", BODY, GOOD)
