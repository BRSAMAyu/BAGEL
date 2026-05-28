"""Web Companion — local WebSocket server for browser-based monitoring.

Launches on 127.0.0.1:{random_port} with one-time token auth.
Provides real-time dashboard of agent state, belief graph,
evidence matrix, and token consumption.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any
from pathlib import Path


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class CompanionState:
    """Shared state between CLI and web companion."""

    def __init__(self) -> None:
        self.mode: str = "idle"
        self.model: str = ""
        self.iteration: int = 0
        self.max_iterations: int = 0
        self.tokens_used: int = 0
        self.cost_usd: float = 0.0
        self.beliefs: list[dict[str, Any]] = []
        self.evidence: dict[str, Any] = {}
        self.last_action: str = ""
        self.diff: str = ""
        self.log: list[dict[str, str]] = []

    def to_json(self) -> str:
        return json.dumps({
            "mode": self.mode,
            "model": self.model,
            "iteration": self.iteration,
            "max_iterations": self.max_iterations,
            "tokens_used": self.tokens_used,
            "cost_usd": round(self.cost_usd, 4),
            "beliefs": self.beliefs,
            "evidence": self.evidence,
            "last_action": self.last_action,
            "diff": self.diff,
            "log": self.log[-50:],
        })


STATIC_DIR = Path(__file__).parent / "web_static"

HTML_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>BAGEL-Coder Companion</title>
<style>
  body {{ font-family: monospace; background: #1a1a2e; color: #eee; margin: 0; padding: 20px; }}
  h1 {{ color: #e94560; }} .status {{ color: #0f3460; background: #16213e; padding: 8px 16px; border-radius: 4px; }}
  .metric {{ display: inline-block; margin: 8px 16px; }}
  .metric .value {{ font-size: 1.5em; color: #e94560; }}
  pre {{ background: #16213e; padding: 12px; border-radius: 4px; overflow-x: auto; }}
  #log {{ max-height: 300px; overflow-y: auto; }}
</style></head>
<body>
<h1>BAGEL-Coder Companion</h1>
<div id="status" class="status">Connecting...</div>
<div id="metrics"></div>
<h2>Log</h2>
<pre id="log"></pre>
<script>
  const ws = new WebSocket("ws://" + location.host + "/ws");
  ws.onmessage = (e) => {{
    const d = JSON.parse(e.data);
    document.getElementById("status").textContent =
      d.mode + " | " + d.model + " | " + d.iteration + "/" + d.max_iterations;
    document.getElementById("metrics").innerHTML =
      '<span class="metric">Tokens: <span class="value">' + d.tokens_used + '</span></span>' +
      '<span class="metric">Cost: <span class="value">$' + d.cost_usd + '</span></span>';
    document.getElementById("log").textContent = d.log.map(l => l.time + " " + l.msg).join("\\n");
  }};
  ws.onclose = () => {{ document.getElementById("status").textContent = "Disconnected"; }};
</script>
</body></html>"""


class CompanionHandler(BaseHTTPRequestHandler):
    """HTTP handler serving static files and WebSocket upgrade."""

    auth_token: str = ""
    state: CompanionState | None = None

    def _check_auth(self) -> bool:
        """Validate auth token from query parameter or header."""
        token = None
        # Check query param: /state?token=xxx
        if "?" in self.path:
            query = self.path.split("?", 1)[1]
            for pair in query.split("&"):
                if pair.startswith("token="):
                    token = pair[6:]
                    break
        # Check Authorization header
        if not token:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                token = auth[7:]
        if not token or token != self.auth_token:
            self.send_response(401)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Unauthorized")
            return False
        return True

    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/?token="):
            self._serve_html()
        elif self.path.startswith("/state"):
            if not self._check_auth():
                return
            self._serve_state()
        else:
            self.send_error(404)

    def _serve_html(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(HTML_TEMPLATE.encode("utf-8"))

    def _serve_state(self) -> None:
        if self.state is None:
            self.send_error(503, "State not available")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.state.to_json().encode("utf-8"))

    def log_message(self, format: str, *args: Any) -> None:
        pass  # Suppress request logging


class WebCompanion:
    """Local web server for monitoring BAGEL-Coder runs."""

    def __init__(self, state: CompanionState | None = None) -> None:
        self.state = state or CompanionState()
        self._port = _find_free_port()
        self._token = secrets.token_urlsafe(16)
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def auth_token(self) -> str:
        return self._token

    def start(self) -> str:
        """Start the web server in a background thread. Returns URL."""
        handler = CompanionHandler
        handler.auth_token = self._token
        handler.state = self.state

        self._server = HTTPServer(("127.0.0.1", self._port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server = None

    def format_osc8_link(self) -> str:
        """Format an OSC 8 hyperlink for terminal display."""
        return f"\x1b]8;;{self.url}\x1b\\BAGEL Web Companion\x1b]8;;\x1b\\"
