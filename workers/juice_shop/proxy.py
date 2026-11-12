"""Owned Juice Shop facade: public verification proof and a fixed backend, never an open proxy.

Serves the ownership proof on port 3000 and forwards everything else to Juice Shop at JUICE_SHOP_BACKEND: the same
network namespace locally (127.0.0.1:3001), its own task on ECS (juice-shop.ush.internal:3001, D23).
"""

import http.client
import os
import re
from collections.abc import Mapping

import boto3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

BACKEND = re.compile(r"^(?P<host>[A-Za-z0-9.-]+):(?P<port>[0-9]{1,5})$")


def backend_address(env: Mapping[str, str]) -> tuple[str, int]:
    """Where Juice Shop listens. The same task by default; its own task on ECS (D23), e.g. juice-shop.ush.internal."""
    value = env.get("JUICE_SHOP_BACKEND", "127.0.0.1:3001")
    match = BACKEND.fullmatch(value)
    if not match or not 0 < int(match["port"]) < 65536:
        raise ValueError("JUICE_SHOP_BACKEND must be host:port")
    return match["host"], int(match["port"])


HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
               "transfer-encoding", "upgrade", "content-length"}
LIMIT = 8 * 1024 * 1024


def verification_proof() -> bytes:
    """Read public ownership proof without replacing the task and changing its registered IP."""
    direct = os.environ.get("JUICE_SHOP_VERIFICATION_TOKEN", "")
    if direct:
        value = direct.encode()
    else:
        client = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "us-east-1"))
        response = client.get_object(Bucket=os.environ["JUICE_SHOP_PROOF_BUCKET"],
                                     Key=os.environ["JUICE_SHOP_PROOF_KEY"])
        with response["Body"] as body:
            value = body.read(1025)
    if len(value) > 1024:
        raise ValueError("ownership proof is too long")
    value = value.strip()
    if not value or b"\n" in value or b"\r" in value:
        raise ValueError("invalid ownership proof")
    return value


class Handler(BaseHTTPRequestHandler):
    backend_host, backend_port = "127.0.0.1", 3001  # set from JUICE_SHOP_BACKEND in main()
    timeout = 10  # a client that stalls mid request is dropped instead of holding a thread forever

    def log_message(self, format: str, *args: object) -> None:
        pass  # Request URLs/headers can contain tokens; do not put them in logs.

    def respond(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_request(self) -> None:
        # The HTTP parser normalizes leading //; judge the original request target as well.
        raw_target = self.requestline.split()[1]
        parsed = urlsplit(self.path)
        if (raw_target.startswith("//") or parsed.scheme or parsed.netloc
                or not self.path.startswith("/") or self.path.startswith("//")):
            self.respond(400, b"Origin-form requests only")
            return
        if parsed.path == "/.well-known/ush-verification.txt":
            if self.command not in ("GET", "HEAD"):
                self.respond(405, b"Method not allowed")
                return
            try:
                proof = verification_proof()
            except Exception:
                self.respond(503, b"Ownership proof is not ready")
                return
            self.respond(200, proof)
            return
        if any("\r" in value or "\n" in value for value in self.headers.values()):
            # Folded (obs-fold) header values would reach Node unchanged; refuse them.
            self.respond(400, b"Folded header values are not supported")
            return
        if self.headers.get("Transfer-Encoding"):
            self.respond(400, b"Chunked request bodies are not supported")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.respond(400, b"Invalid body length")
            return
        if not 0 <= length <= LIMIT:
            self.respond(413, b"Request too large")
            return
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_HEADERS}
        connection = http.client.HTTPConnection(self.backend_host, self.backend_port, timeout=10)
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read(LIMIT + 1)
            if len(payload) > LIMIT:
                self.respond(502, b"Response too large")
                return
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in HOP_HEADERS:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except (OSError, ValueError, http.client.HTTPException):
            self.respond(502, b"Practice target is not ready")
        finally:
            connection.close()

    do_GET = handle_request
    do_HEAD = handle_request
    do_POST = handle_request
    do_PUT = handle_request
    do_PATCH = handle_request
    do_DELETE = handle_request
    do_OPTIONS = handle_request


def main() -> None:
    direct = bool(os.environ.get("JUICE_SHOP_VERIFICATION_TOKEN"))
    stored = bool(os.environ.get("JUICE_SHOP_PROOF_BUCKET") and os.environ.get("JUICE_SHOP_PROOF_KEY"))
    if direct == stored:
        raise SystemExit("Configure exactly one ownership-proof source: local token or S3 bucket/key")
    Handler.backend_host, Handler.backend_port = backend_address(os.environ)
    ThreadingHTTPServer(("0.0.0.0", 3000), Handler).serve_forever()


if __name__ == "__main__":
    main()
