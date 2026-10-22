"""Stable identity for a finding across scans.

SAST:    rule + file + hash of the whitespace normalized code snippet.
         The line number is left out on purpose so a finding keeps its
         identity when unrelated code shifts it up or down.
Pentest: rule + HTTP method + normalized endpoint + parameter.
"""

import hashlib
import re

from .models import Finding, ScanType

_SEP = "\x1f"
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_PLACEHOLDER = re.compile(r"^(:\w+|\{\w+\}|<[\w:]+>)$")


def _sha(*parts: str) -> str:
    return hashlib.sha256(_SEP.join(parts).encode()).hexdigest()


def normalize_snippet(snippet: str | None) -> str:
    return " ".join((snippet or "").split())


def normalize_path(file: str | None) -> str:
    p = (file or "").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def normalize_endpoint(endpoint: str | None) -> str:
    """'/users/42/?x=1' and '/users/:id' both become '/users/{id}'."""
    path = (endpoint or "/").split("?", 1)[0].split("#", 1)[0]
    segments = []
    for seg in path.strip("/").split("/"):
        if not seg:
            continue
        if seg.isdigit() or _UUID.match(seg) or _PLACEHOLDER.match(seg):
            segments.append("{id}")
        else:
            segments.append(seg)
    return "/" + "/".join(segments)


def fingerprint(f: Finding) -> str:
    if f.scan_type == ScanType.SAST:
        snippet_hash = hashlib.sha256(normalize_snippet(f.snippet).encode()).hexdigest()
        return _sha("sast", f.rule_id, normalize_path(f.file), snippet_hash)
    return _sha("pentest", f.rule_id, (f.method or "GET").upper(),
                normalize_endpoint(f.endpoint), f.parameter or "")
