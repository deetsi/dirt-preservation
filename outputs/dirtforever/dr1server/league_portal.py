"""Loopback-only management UI for the opt-in local league test."""

import html
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs


class Portal:
    def __init__(self, app):
        self.app = app
        self.token = secrets.token_urlsafe(32)
        portal = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, text):
                body = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
                )
                self.end_headers()
                self.wfile.write(body)

            def valid_host(self):
                return self.headers.get("Host") == portal.host

            def do_GET(self):
                if not self.valid_host():
                    self.reply(403, "Invalid host")
                    return
                if self.path != "/":
                    self.reply(404, "Not found")
                    return
                self.reply(200, portal.page())

            def do_POST(self):
                if not self.valid_host() or self.headers.get("Origin") not in (
                    None,
                    portal.url.rstrip("/"),
                ):
                    self.reply(403, "Invalid origin")
                    return
                if (
                    self.path != "/action"
                    or self.headers.get("Content-Type", "").split(";")[0]
                    != "application/x-www-form-urlencoded"
                ):
                    self.reply(400, "Invalid request")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 4096:
                        raise ValueError("Invalid body length")
                    fields = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=8)
                    if not secrets.compare_digest(fields.get("token", [""])[0], portal.token):
                        self.reply(403, "Invalid form token")
                        return
                    if portal.app.player_name == "Local Driver":
                        raise ValueError(
                            "Sign in through the game before creating or joining a league"
                        )
                    portal.app.league.action(
                        fields.get("action", [""])[0],
                        fields.get("name", [""])[0],
                        portal.app.player_name,
                    )
                except (ValueError, UnicodeError) as exc:
                    self.reply(400, html.escape(str(exc)))
                    return
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = "127.0.0.1:" + str(self.server.server_port)
        self.url = "http://" + self.host + "/"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.server.server_close()

    def page(self):
        d = self.app.league.snapshot()
        own, guest = d["leagues"]
        esc = html.escape

        def form(action, label, extra=""):
            return f'<form method="post" action="/action"><input type="hidden" name="token" value="{self.token}"><input type="hidden" name="action" value="{action}">{extra}<button>{label}</button></form>'

        body = "<h1>Local leagues</h1><p>Signed in as " + esc(self.app.player_name) + ".</p>"
        body += "<h2>Your league</h2>"
        if not own["created"]:
            body += form(
                "create",
                "Create league",
                '<label>League name <input name="name" value="My Local League" maxlength="70" required></label> ',
            )
        else:
            body += "<p>" + esc(own["name"]) + "</p>"
            body += (
                "<p>Season published. Return to Leagues in the game.</p>"
                if own["published"]
                else form("season", "Publish one-stage test season")
            )
        body += (
            "<h2>Join a league</h2><p>"
            + esc(guest["name"])
            + " — hosted by a simulated local organizer, not another Steam player.</p>"
        )
        body += (
            "<p>Joined. Return to Leagues in the game.</p>"
            if 1 in guest["members"]
            else form("join", "Join test league")
        )
        body += "<p>Test seasons contain one stage. Their fixed deadlines are set when preparing the test. GG recognition after completion and expiry is under investigation.</p>"
        return (
            '<!doctype html><meta charset="utf-8"><title>DR1 Local Leagues</title><style>body{font:18px system-ui;max-width:780px;margin:50px auto;padding:20px;background:#17242b;color:#f3f5f6}button,input{font:inherit;padding:10px;margin:8px 0}button{cursor:pointer}h2{margin-top:40px}</style>'
            + body
        )
