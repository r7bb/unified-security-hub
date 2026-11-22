"""Owned target facade: proof publication, bounded fixed-backend proxying, no open proxy or public hosting."""

import http.client
import importlib.util
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def proxy(monkeypatch):
    spec = importlib.util.spec_from_file_location("juice_shop_proxy", ROOT / "workers/juice_shop/proxy.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("JUICE_SHOP_VERIFICATION_TOKEN", "ush-local-fixture-proof")
    yield module


@pytest.fixture
def server(proxy):
    requests = []

    class Backend(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object):
            pass

        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"owned app response")

    backend = ThreadingHTTPServer(("127.0.0.1", 0), Backend)

    setattr(proxy.Handler, "backend_port", backend.server_port)
    front = ThreadingHTTPServer(("127.0.0.1", 0), proxy.Handler)
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (backend, front)]
    for thread in threads:
        thread.start()
    try:
        yield front.server_port, requests
    finally:
        for service in (front, backend):
            service.shutdown()
            service.server_close()
        for thread in threads:
            thread.join()


def request(server, path, method="GET", headers=None):
    client = http.client.HTTPConnection("127.0.0.1", server[0], timeout=3)
    try:
        client.request(method, path, headers=headers or {})
        response = client.getresponse()
        return response.status, response.read()
    finally:
        client.close()


def test_ownership_proof_is_served_without_forwarding_to_app(server):
    status, body = request(server, "/.well-known/ush-verification.txt")
    assert (status, body) == (200, b"ush-local-fixture-proof")
    assert server[1] == []
    assert request(server, "/.well-known/ush-verification.txt", "POST")[0] == 405


def test_normal_app_paths_reach_only_the_fixed_local_backend(server):
    assert request(server, "/rest/products/search?q=apple") == (200, b"owned app response")
    assert server[1] == ["/rest/products/search?q=apple"]


@pytest.mark.parametrize("path", ["http://192.0.2.1/", "//192.0.2.1/"])
def test_absolute_and_network_path_requests_cannot_turn_facade_into_a_proxy(server, path):
    assert request(server, path)[0] == 400
    assert server[1] == []


def test_invalid_and_oversized_request_bodies_are_rejected(server):
    assert request(server, "/", "POST", {"Content-Length": "invalid"})[0] == 400
    assert request(server, "/", "POST", {"Content-Length": str(9 * 1024 * 1024)})[0] == 413
    assert request(server, "/", "POST", {"Transfer-Encoding": "chunked"})[0] == 400
    assert server[1] == []


def test_s3_proof_can_rotate_without_task_restart_or_url_change(proxy, monkeypatch):
    monkeypatch.delenv("JUICE_SHOP_VERIFICATION_TOKEN")
    monkeypatch.setenv("JUICE_SHOP_PROOF_BUCKET", "ush-artifacts")
    monkeypatch.setenv("JUICE_SHOP_PROOF_KEY", "targets/juice-shop-verification.txt")
    calls = []
    values = [b"ush-before\n", b"ush-after\n"]

    def get_object(**kwargs):
        calls.append(kwargs)
        return {"Body": io.BytesIO(values.pop(0))}

    monkeypatch.setattr(proxy.boto3, "client", lambda *args, **kwargs: SimpleNamespace(get_object=get_object))
    assert proxy.verification_proof() == b"ush-before"
    assert proxy.verification_proof() == b"ush-after"
    assert calls == [{"Bucket": "ush-artifacts", "Key": "targets/juice-shop-verification.txt"}] * 2


def test_unavailable_proof_is_a_generic_503_without_error_text(proxy, server, monkeypatch):
    def unavailable():
        raise RuntimeError("private-credential")

    monkeypatch.setattr(proxy, "verification_proof", unavailable)
    assert request(server, "/.well-known/ush-verification.txt") == (503, b"Ownership proof is not ready")


def raw(server, data: bytes, wait: float = 3.0) -> bytes:
    import socket

    with socket.create_connection(("127.0.0.1", server[0]), timeout=wait) as conn:
        conn.sendall(data)
        chunks = []
        while chunk := conn.recv(4096):
            chunks.append(chunk)
        return b"".join(chunks)


def test_a_stalled_client_is_dropped_instead_of_holding_a_thread(proxy, server, monkeypatch):
    assert proxy.Handler.timeout and proxy.Handler.timeout <= 10
    monkeypatch.setattr(proxy.Handler, "timeout", 0.5)
    # Promises a body and never sends it; the facade must give up, not wait forever.
    started = __import__("time").monotonic()
    raw(server, b"POST /api HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\n")
    assert __import__("time").monotonic() - started < 3


def test_folded_header_values_are_refused_not_forwarded(server):
    reply = raw(server, b"GET /api HTTP/1.1\r\nHost: x\r\nX-Evil: a\r\n b\r\n\r\n")
    assert reply.startswith(b"HTTP/1.0 400")
    assert server[1] == []


@pytest.mark.parametrize("env, expected", [
    ({}, ("127.0.0.1", 3001)),                                                   # same task, local and compose
    ({"JUICE_SHOP_BACKEND": "juice-shop.ush.internal:3001"}, ("juice-shop.ush.internal", 3001)),  # D23 on ECS
])
def test_the_backend_address_is_configurable(proxy, env, expected):
    assert proxy.backend_address(env) == expected


@pytest.mark.parametrize("value", ["juice-shop", "juice-shop:0", "juice-shop:70000", "http://juice-shop:3001",
                                   "juice shop:3001", ":3001", "juice-shop:3001/path",
                                   "juice-shop:3001\n"])
def test_a_malformed_backend_address_stops_the_facade(proxy, value):
    with pytest.raises(ValueError):
        proxy.backend_address({"JUICE_SHOP_BACKEND": value})
