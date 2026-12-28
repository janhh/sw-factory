"""Local, read-only HTTP and Server-Sent Events dashboard."""

from __future__ import annotations

import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .state import FeatureStore, StateError

STATIC_DIRECTORY = Path(__file__).resolve().with_name("static")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
ARTIFACT_ROUTE = re.compile(r"^/api/features/(F\d{3,})/artifacts$")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
}


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], store: FeatureStore):
        super().__init__(address, DashboardHandler)
        self.store = store


class DashboardHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: DashboardServer

    def log_message(self, format: str, *args: Any) -> None:
        # Keep the terminal quiet while the browser polls or reconnects.
        return

    def _headers(self, content_type: str, length: int | None = None) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        if length is not None:
            self.send_header("Content-Length", str(length))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()

    def _json(self, value: Any, status: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self._headers("application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _read_only_error(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "GET")
        body = b'{"error":"The dashboard is read-only."}'
        self._headers("application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    do_POST = _read_only_error
    do_PUT = _read_only_error
    do_PATCH = _read_only_error
    do_DELETE = _read_only_error

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        try:
            if path in STATIC_FILES:
                self._static(path)
            elif path == "/api/health":
                self._json({"ok": True})
            elif path == "/api/features":
                self._json(self.server.store.snapshot())
            elif path == "/api/events":
                self._events()
            else:
                match = ARTIFACT_ROUTE.fullmatch(path)
                if match:
                    self._json(self.server.store.artifacts(match.group(1)))
                else:
                    self._json({"error": "Not found."}, 404)
        except StateError as exc:
            self._json({"error": str(exc)}, 404)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as exc:  # Keep malformed local data from killing the server.
            print(f"Dashboard request failed: {exc}", file=sys.stderr)
            if not self.wfile.closed:
                try:
                    self._json({"error": "Internal dashboard error."}, 500)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True

    def _static(self, route: str) -> None:
        filename, content_type = STATIC_FILES[route]
        body = (STATIC_DIRECTORY / filename).read_bytes()
        self.send_response(200)
        self._headers(content_type, len(body))
        self.wfile.write(body)

    def _events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(b"retry: 3000\n\n")
        self.wfile.flush()

        fingerprint: tuple[tuple[str, int, int], ...] | None = None
        last_keepalive = time.monotonic()
        try:
            while True:
                current = self.server.store.fingerprint()
                now = time.monotonic()
                if current != fingerprint:
                    payload = json.dumps(
                        self.server.store.snapshot(), ensure_ascii=False, separators=(",", ":")
                    )
                    self.wfile.write(f"event: features\ndata: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    fingerprint = current
                    last_keepalive = now
                elif now - last_keepalive >= 15:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    last_keepalive = now
                time.sleep(1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.close_connection = True


def serve(store: FeatureStore, port: int) -> None:
    server = DashboardServer(("127.0.0.1", port), store)
    actual_port = server.server_address[1]
    print(f"Software Factory dashboard: http://127.0.0.1:{actual_port}", file=sys.stderr)
    print("Read-only; press Ctrl+C to stop.", file=sys.stderr)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
