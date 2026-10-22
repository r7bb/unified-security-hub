from ush_core.envelope import build_envelope
from ush_core.normalize import parse_envelope


def test_envelope_round_trip():
    env = build_envelope("j1", "sast", [{"tool": "semgrep", "output": {"results": []}}], started_at="t")
    assert env["schema"] == "ush.raw/v1" and "error" not in env
    assert parse_envelope(env) == []


def test_error_envelope():
    env = build_envelope("j1", "pentest", [], started_at="t", error="boom")
    assert env["error"] == "boom"
