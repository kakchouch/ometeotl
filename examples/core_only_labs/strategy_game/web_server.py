"""Tiny HTTP server exposing the examples strategy game web UI."""

from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, urlsplit

from examples.core_only_labs.strategy_game.engine import (
    apply_player_action,
    create_initial_state,
    serialize_state_for_ui,
    step_ai_turn,
)

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web"
GAME_STATE = create_initial_state()
# ThreadingHTTPServer answers each request on its own thread: every read or
# write of GAME_STATE happens under this lock, so two clicks cannot interleave
# a player action, an AI turn and a reset.
_state_lock = threading.Lock()
MAX_BODY_BYTES = 1_000_000  # largest request body the lab will read
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class StrategyGameHandler(BaseHTTPRequestHandler):
    """Serve static UI and JSON endpoints for the local strategy game."""

    server_version = "LocalLabStrategyGame/0.1"

    def _send_json(self, payload: dict[str, object], status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, body: str, status: int = 200) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _is_trusted_request(self) -> bool:
        """Return False for a request a browser sent on behalf of another site.

        The Host header must name a loopback address (otherwise a DNS-rebound
        domain could reach the lab), and a request carrying an Origin header
        must come from the lab's own origin. Clients that send neither header
        (curl, scripts) are accepted.
        """
        host = str(self.headers.get("Host") or "")
        if host and urlsplit("//" + host).hostname not in _LOOPBACK_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or (bool(host) and origin == f"http://{host}")

    def _refuse_untrusted_request(self) -> bool:
        """Answer 403 and return True if the request must not be processed."""
        if self._is_trusted_request():
            return False
        self._send_json(
            {"error": "Cross-origin request refused"}, status=HTTPStatus.FORBIDDEN
        )
        return True

    def _read_json_body(self) -> dict[str, object] | None:
        """Return the posted JSON object, {} without a body, None if malformed."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY_BYTES:
            return None
        if length == 0:
            return {}
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None
        return payload if isinstance(payload, dict) else None

    def _send_static(self, relative_path: str) -> None:
        file_path = WEB_DIR / relative_path
        if not file_path.exists() or not file_path.is_file():
            self._send_text("Not found", status=HTTPStatus.NOT_FOUND)
            return

        suffix = file_path.suffix.lower()
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }.get(suffix, "application/octet-stream")

        body = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self._refuse_untrusted_request():
            return
        parsed = urlparse(self.path)

        if parsed.path in {"/", "/index.html"}:
            self._send_static("index.html")
            return
        if parsed.path == "/styles.css":
            self._send_static("styles.css")
            return
        if parsed.path == "/app.js":
            self._send_static("app.js")
            return
        if parsed.path == "/api/state":
            with _state_lock:
                state = serialize_state_for_ui(GAME_STATE)
            self._send_json(state)
            return

        self._send_text("Not found", status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        global GAME_STATE
        if self._refuse_untrusted_request():
            return
        parsed = urlparse(self.path)
        payload = self._read_json_body()
        if payload is None:
            self._send_json(
                {"error": "Request body must be a JSON object"},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        if parsed.path == "/api/action":
            action_type = str(payload.get("action_type") or "")
            target = str(payload.get("target") or "")
            try:
                with _state_lock:
                    apply_player_action(
                        GAME_STATE, action_type=action_type, target=target
                    )
                    if not GAME_STATE.game_over:
                        step_ai_turn(GAME_STATE)
                    state = serialize_state_for_ui(GAME_STATE)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(state)
            return

        if parsed.path == "/api/reset":
            new_state = create_initial_state()
            with _state_lock:
                GAME_STATE = new_state
                state = serialize_state_for_ui(GAME_STATE)
            self._send_json(state)
            return

        self._send_text("Not found", status=HTTPStatus.NOT_FOUND)


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local strategy game web server."""

    server = ThreadingHTTPServer((host, port), StrategyGameHandler)
    print(f"Strategy game web UI: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
