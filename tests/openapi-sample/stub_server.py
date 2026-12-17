#!/usr/bin/env python3
"""Tiny stand-in for a separately running API server (self-test only).

  python3 stub_server.py <port> good   responses follow openapi.yaml
  python3 stub_server.py <port> bad    GET /users/1 breaks the spec (id is a string, email
                                       missing) while name stays "kim", so a status+name test passes
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT, MODE = int(sys.argv[1]), sys.argv[2]


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"status": "up"})
        if self.path == "/users/1":
            if MODE == "bad":
                return self.send(200, {"id": "1", "name": "kim"})
            return self.send(200, {"id": 1, "name": "kim", "email": "kim@example.com"})
        if self.path.startswith("/users/"):
            return self.send(404, {"code": "USER_NOT_FOUND", "message": "no such user"})
        if self.path == "/debug/info":  # not in the spec
            return self.send(200, {"build": "selftest"})
        return self.send(404, {"code": "NOT_FOUND", "message": self.path})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/users":
            if not body.get("email"):
                return self.send(400, {"code": "VALIDATION", "message": "email is required"})
            return self.send(201, {"id": 7, "name": body.get("name"), "email": body["email"]})
        return self.send(404, {"code": "NOT_FOUND", "message": self.path})

    def log_message(self, *args):
        pass


HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
