"""GitHub webhook signature verification (STRIDE: Spoofing)."""

import hashlib
import hmac


def verify_github_signature(secret: str | bytes, body: bytes, signature_header: str | None) -> bool:
    """Check the X-Hub-Signature-256 header against the raw request body.

    Always verify the raw bytes, never a re-serialized JSON body.
    """
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    key = secret.encode() if isinstance(secret, str) else secret
    expected = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)
