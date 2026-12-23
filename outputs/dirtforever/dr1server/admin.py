"""Loopback HTTP dashboard for the local DR1 publisher.

Like dr2server.httpd, this module owns HTTP routing and response encoding.
The publisher owns event validation and durable state; the browser never edits
published event files directly. This is not a public authentication service.
"""

import json
import secrets
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def create_admin_server(publisher, dashboard_path: Path, port: int = 8765) -> ThreadingHTTPServer:
    """Create an unstarted loopback listener; the caller owns its lifetime."""
    token = secrets.token_urlsafe(32)

    class AdminRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, value, kind="application/json"):
            body = (
                json.dumps(value, ensure_ascii=False).encode()
                if kind == "application/json"
                else value.encode()
            )
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, write=False):
            # A loopback bind alone does not prevent another website from posting
            # through the browser. Require our host and process-local write token.
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return False
            if write and (
                self.headers.get("Origin")
                not in (None, f"http://127.0.0.1:{self.server.server_port}")
                or self.headers.get("X-DR1-Token") != token
            ):
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return self.reply(403, {"error": "Use the loopback dashboard URL"})
            if self.path == "/health":
                delta_info = getattr(publisher, "delta_info", {}) or {}
                return self.reply(
                    200,
                    {
                        "service": "dr1-persistent",
                        "game_port": 8443,
                        "ready": publisher.app is not None,
                        "delta_enabled": bool(delta_info.get("enabled")),
                        "delta_wr_offset_percent": delta_info.get("wr_offset_percent"),
                    },
                )
            if self.path == "/":
                return self.reply(
                    200,
                    Path(dashboard_path).read_text(encoding="utf-8").replace("__TOKEN__", token),
                    "text/html",
                )
            # Explicit routes prevent URL paths from becoming arbitrary file reads.
            assets = {
                "/static/dashboard.js": ("dashboard.js", "text/javascript"),
                "/static/dashboard.css": ("dashboard.css", "text/css"),
            }
            if self.path in assets:
                filename, kind = assets[self.path]
                return self.reply(
                    200, (Path(dashboard_path).parent / filename).read_text(encoding="utf-8"), kind
                )
            if self.path == "/api/catalog":
                return self.reply(200, publisher.catalog)
            if self.path == "/api/state":
                return self.reply(200, publisher.state())
            if self.path == "/api/deltas":
                return self.reply(200, publisher.delta_catalog())
            self.reply(404, {"error": "Not found"})

        def do_POST(self):
            if not self.allowed(True):
                return self.reply(403, {"error": "Invalid dashboard token/origin"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError("Request must be 1 byte–1 MiB")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object")
                if self.path == "/api/leagues":
                    return self.reply(201, publisher.publish(data))
                if self.path == "/api/replenish":
                    publisher.maintain()
                    return self.reply(200, publisher.state())
                if self.path == "/api/reroll":
                    return self.reply(200, publisher.reroll(data.get("new_player_friendly")))
                if self.path == "/api/settings":
                    return self.reply(200, publisher.update_settings(data))
                if self.path == "/api/delta-settings":
                    return self.reply(
                        200, publisher.update_delta_offset(data.get("wr_offset_percent"))
                    )
                return self.reply(404, {"error": "Not found"})
            except (ValueError, KeyError, TypeError) as exc:
                self.reply(400, {"error": str(exc)})
            except Exception as exc:
                self.reply(500, {"error": str(exc)})

    return ThreadingHTTPServer(("127.0.0.1", port), AdminRequestHandler)
