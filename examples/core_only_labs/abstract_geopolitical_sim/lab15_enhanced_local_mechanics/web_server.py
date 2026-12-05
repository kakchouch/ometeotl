"""Minimal HTTP server for the Lab 15 — Enhanced Local Mechanics simulation web UI.

Endpoints:
  GET  /api/state        — full serialised SimState as JSON
  POST /api/step         — advance one tick
  POST /api/reset        — reinitialise with optional config body (JSON)
  POST /api/config       — update config and reinitialise
  POST /api/autorun      — body: {"running": true/false, "interval_ms": N}

Static files served from ./web/ relative to this file.

Usage:
    python -m examples.lab15_enhanced_local_mechanics.web_server
    # then open http://127.0.0.1:8778
"""

from __future__ import annotations

import copy
from collections import deque
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .config import SimConfig
from .engine import SimState, create_sim, serialize_state, step

# --------------------------------------------------------------------------- #
# Shared global state                                                           #
# --------------------------------------------------------------------------- #

_DEFAULT_CONFIG = SimConfig()
SIM_STATE: SimState = create_sim(_DEFAULT_CONFIG)
_state_lock = threading.Lock()

_MAX_HISTORY = 40
_AUTORUN_HISTORY_STRIDE = 4
_history: deque[SimState] = deque(maxlen=_MAX_HISTORY)

# Auto-run state
_autorun_running = False
_autorun_interval_s = 1.0
_autorun_thread: threading.Thread | None = None

STATIC_DIR = Path(__file__).parent / "web"
PORT = 8778  # Dedicated Lab 15 port
MAX_BODY_BYTES = 1_000_000  # largest request body the lab will read
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


# --------------------------------------------------------------------------- #
# Auto-run background thread                                                   #
# --------------------------------------------------------------------------- #


def _push_history(state: SimState) -> None:
    if _MAX_HISTORY <= 0:
        return
    _history.append(copy.deepcopy(state))


def _autorun_loop() -> None:
    global SIM_STATE, _autorun_running
    while _autorun_running:
        with _state_lock:
            if SIM_STATE.game_over:
                _autorun_running = False
                break
            # Keep step-back useful without deep-copying full state every tick.
            if _AUTORUN_HISTORY_STRIDE <= 1 or SIM_STATE.tick % _AUTORUN_HISTORY_STRIDE == 0:
                _push_history(SIM_STATE)
            step(SIM_STATE)
        time.sleep(_autorun_interval_s)


def _start_autorun(interval_s: float) -> None:
    global _autorun_running, _autorun_interval_s, _autorun_thread
    _autorun_interval_s = max(0.05, interval_s)
    if _autorun_running:
        return
    _autorun_running = True
    _autorun_thread = threading.Thread(target=_autorun_loop, daemon=True)
    _autorun_thread.start()


def _stop_autorun() -> None:
    global _autorun_running
    _autorun_running = False


# --------------------------------------------------------------------------- #
# Request handler                                                              #
# --------------------------------------------------------------------------- #


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:  # silence default log
        pass

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, msg: str, status: int = 400) -> None:
        self._send_json({"error": msg}, status)

    def _read_json_body(self) -> dict:
        """Return the JSON object sent by the client, or {} for anything else.

        The body comes from the network: a missing, negative, oversized or
        non-numeric Content-Length, invalid JSON, or a JSON value that is not
        an object must not crash the handler.
        """
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return {}
        if length <= 0 or length > MAX_BODY_BYTES:
            return {}
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return {}
        return body if isinstance(body, dict) else {}

    def _is_trusted_request(self) -> bool:
        """Return False for a request a browser sent on behalf of another site.

        The lab only listens on loopback, but any page open in the browser can
        still send it requests. The Host header must name a loopback address
        (otherwise a DNS-rebound domain could reach the lab), and a request
        carrying an Origin header must come from the lab's own origin.
        Clients that send neither header (curl, scripts) are not browsers
        acting for a third party and are accepted.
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
        self._send_error_json("Cross-origin request refused", 403)
        return True

    @staticmethod
    def _resolve_static_file(path: str) -> Path | None:
        """Return the file to serve for *path*, or None if it is not servable.

        Only regular files located inside STATIC_DIR are served. Without this
        check a request such as "/../engine.py" or "/C:/Windows/win.ini" would
        return any file readable by the user running the lab.
        """
        static_root = STATIC_DIR.resolve()
        try:
            file_path = (static_root / path.lstrip("/")).resolve()
            if static_root not in file_path.parents or not file_path.is_file():
                return None
        except (OSError, ValueError):
            return None
        return file_path

    def _serve_static(self, path: str) -> None:
        if path == "/" or path == "":
            path = "/index.html"
        file_path = self._resolve_static_file(path)
        if file_path is None:
            self.send_response(404)
            self.end_headers()
            return
        suffix = file_path.suffix.lower()
        mime = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css",
            ".js": "application/javascript",
            ".ico": "image/x-icon",
        }.get(suffix, "application/octet-stream")
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ------------------------------------------------------------------ #
    # Routing                                                              #
    # ------------------------------------------------------------------ #

    def do_GET(self) -> None:
        if self._refuse_untrusted_request():
            return
        path = self.path.split("?")[0]
        if path == "/api/state":
            with _state_lock:
                data = serialize_state(SIM_STATE)
                data["history_size"] = len(_history)
            self._send_json(data)
        else:
            self._serve_static(path)

    def do_POST(self) -> None:
        global SIM_STATE, _autorun_running
        if self._refuse_untrusted_request():
            return

        path = self.path.split("?")[0]
        body = self._read_json_body()

        if path == "/api/step":
            with _state_lock:
                _push_history(SIM_STATE)
                step(SIM_STATE)
                data = serialize_state(SIM_STATE)
                data["history_size"] = len(_history)
            self._send_json(data)

        elif path == "/api/step_back":
            with _state_lock:
                if _history:
                    SIM_STATE = _history.pop()
                data = serialize_state(SIM_STATE)
                data["history_size"] = len(_history)
            self._send_json(data)

        elif path == "/api/reset":
            _stop_autorun()
            try:
                cfg = SimConfig.from_dict(body) if body else SimConfig()
                cfg.validate()
                new_state = create_sim(cfg)
            except (ValueError, TypeError) as exc:
                self._send_error_json(str(exc))
                return
            with _state_lock:
                SIM_STATE = new_state
                _history.clear()
                data = serialize_state(SIM_STATE)
                data["history_size"] = 0
            self._send_json(data)

        elif path == "/api/config":
            _stop_autorun()
            try:
                with _state_lock:
                    current_cfg_dict = SIM_STATE.config.to_dict()
                current_cfg_dict.update(body)
                cfg = SimConfig.from_dict(current_cfg_dict)
                cfg.validate()
                new_state = create_sim(cfg)
            except (ValueError, TypeError) as exc:
                self._send_error_json(str(exc))
                return
            with _state_lock:
                SIM_STATE = new_state
                _history.clear()
                data = serialize_state(SIM_STATE)
                data["history_size"] = 0
            self._send_json(data)

        elif path == "/api/autorun":
            running = body.get("running", False)
            interval_ms = float(body.get("interval_ms", 1000))
            if running:
                _start_autorun(interval_ms / 1000.0)
            else:
                _stop_autorun()
            self._send_json({"autorun": _autorun_running, "interval_ms": interval_ms})

        else:
            self._send_error_json("Not found", 404)


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #


def run_server(port: int = PORT) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    print(f"Lab 15 — Enhanced Local Mechanics server running at http://127.0.0.1:{port}/")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        _stop_autorun()
        server.server_close()


if __name__ == "__main__":
    run_server()
