"""A local proxy that adds the signed-in person's token to MCP requests, so the token is never in the agent's environment.

Claude Code and every command it runs inherit the process environment and can read files in the workspace. If the token were
in an environment variable or in the MCP configuration, a prompt injection that gets the agent to run a command could read
it and send it out. The harness keeps the token in its own memory instead. It starts this proxy on the loopback interface,
points Claude Code's MCP configuration at the proxy, and the proxy forwards each request to the real MCP server with the
``Authorization`` header added. The agent can still make the MCP calls it is allowed to make, but it never holds the token.

The proxy lives for one turn. Its URL contains a random path segment so another process on the host cannot guess it.
"""
from __future__ import annotations

import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .net import urlopen_https

_REQUEST_HEADERS = ("content-type", "accept", "mcp-session-id", "mcp-protocol-version", "last-event-id")
_RESPONSE_HEADERS = ("content-type", "mcp-session-id", "cache-control")
_CHUNK = 4096
_TIMEOUT = 120.0


class TokenProxy:
    """``TokenProxy({"ticket_data": "https://.../mcp"}, token).start()`` returns ``{"ticket_data": "http://127.0.0.1:PORT/<random>/ticket_data"}``."""

    def __init__(self, upstreams: dict[str, str], token: str):
        self._upstreams = dict(upstreams)
        self._token = token
        self._prefix = secrets.token_urlsafe(18)
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> dict[str, str]:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.0 with no Content-Length: the end of a streamed (SSE) response is the end of the connection.
            def log_message(self, *args):  # no request log: paths and headers are not for the log
                return

            def _forward(self):
                parts = self.path.split("?", 1)[0].strip("/").split("/")
                upstream = proxy._upstreams.get(parts[1]) if len(parts) == 2 and parts[0] == proxy._prefix else None
                if not upstream:
                    self.send_error(404)
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                headers = {h: self.headers[h] for h in _REQUEST_HEADERS if self.headers.get(h)}
                headers["Authorization"] = f"Bearer {proxy._token}"
                req = urllib.request.Request(upstream, data=body, method=self.command, headers=headers)
                try:
                    resp = urlopen_https(req, _TIMEOUT)
                except urllib.error.HTTPError as e:
                    resp = e
                except (urllib.error.URLError, ValueError, TimeoutError):
                    self.send_error(502)
                    return
                with resp:
                    self.send_response(resp.status if hasattr(resp, "status") else resp.code)
                    for h in _RESPONSE_HEADERS:
                        if resp.headers.get(h):
                            self.send_header(h, resp.headers[h])
                    self.end_headers()
                    while chunk := resp.read1(_CHUNK) if hasattr(resp, "read1") else resp.read(_CHUNK):
                        self.wfile.write(chunk)
                        self.wfile.flush()

            do_POST = do_GET = do_DELETE = _forward

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        port = self._server.server_address[1]
        return {name: f"http://127.0.0.1:{port}/{self._prefix}/{name}" for name in self._upstreams}

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
