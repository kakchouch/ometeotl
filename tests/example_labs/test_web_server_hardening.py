"""Regression tests for the web servers shipped with the example labs.

Each lab keeps its own self-contained ``web_server.py``. They all expose the
same two network-facing helpers, and both must stay safe:

- ``_resolve_static_file`` only serves regular files inside the lab's ``web``
  directory (no ``..`` traversal, no absolute path);
- ``_read_json_body`` turns any malformed request body into ``{}`` instead of
  raising inside the handler;
- ``_is_trusted_request`` refuses requests a browser sends on behalf of
  another site (foreign ``Origin``, non-loopback ``Host``), and no response
  carries a wildcard CORS header.

The handlers are exercised directly, without opening a socket.
"""

from __future__ import annotations

import importlib
import io
import json
import threading
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = REPO_ROOT / "examples"


def _lab_server_modules() -> list[str]:
    """Dotted names of every lab server that serves files from a directory."""
    modules = []
    for server_file in sorted(EXAMPLES_DIR.rglob("web_server.py")):
        if "_resolve_static_file" not in server_file.read_text(encoding="utf-8"):
            continue  # e.g. strategy_game serves a fixed allowlist of files
        relative = server_file.relative_to(REPO_ROOT).with_suffix("")
        modules.append(".".join(relative.parts))
    return modules


LAB_SERVER_MODULES = _lab_server_modules()


def test_every_directory_serving_lab_server_is_covered():
    """Discovery must keep finding the labs; an empty list would hide a regression."""
    servers_with_static_dir = [
        server_file
        for server_file in EXAMPLES_DIR.rglob("web_server.py")
        if "STATIC_DIR" in server_file.read_text(encoding="utf-8")
    ]

    assert len(LAB_SERVER_MODULES) >= 15
    assert len(LAB_SERVER_MODULES) == len(servers_with_static_dir)


@pytest.fixture(params=LAB_SERVER_MODULES, ids=lambda name: name.split(".")[-2])
def lab_server(request: pytest.FixtureRequest) -> ModuleType:
    return importlib.import_module(request.param)


def _handler(module: ModuleType, *, headers: dict | None = None, body: bytes = b""):
    """Build a request handler wired to in-memory streams instead of a socket."""
    handler = module._Handler.__new__(module._Handler)
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.headers = dict(headers or {})
    handler.request_version = "HTTP/1.1"
    handler.requestline = "GET / HTTP/1.1"
    handler.command = "GET"
    handler.client_address = ("127.0.0.1", 0)
    handler.close_connection = True
    return handler


def _status_and_body(handler) -> tuple[int, bytes]:
    raw = handler.wfile.getvalue()
    head, _, body = raw.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------


def test_static_resolver_serves_files_of_the_web_directory(lab_server):
    """A regular file of the lab's web directory resolves to itself."""
    index = lab_server.STATIC_DIR / "index.html"

    resolved = lab_server._Handler._resolve_static_file("/index.html")

    assert index.is_file()
    assert resolved == index.resolve()


def test_static_resolver_refuses_paths_outside_the_web_directory(lab_server):
    """Traversal and absolute paths must never resolve, even to existing files."""
    server_source = Path(lab_server.__file__).resolve()
    hostile_paths = [
        "/../web_server.py",
        "/../../../../pyproject.toml",
        "/..\\web_server.py",
        "/subdir/../../web_server.py",
        "/" + server_source.as_posix(),
        "/" + str(server_source),
        "/C:/Windows/win.ini",
        "/does-not-exist.html",
        "/",
        "",
        "/index.html\x00.png",
    ]

    assert server_source.is_file()
    for path in hostile_paths:
        assert lab_server._Handler._resolve_static_file(path) is None, path


def test_static_handler_answers_404_without_leaking_file_content(lab_server):
    """The HTTP layer turns a refused path into an empty 404."""
    refused = _handler(lab_server)
    refused._serve_static("/../web_server.py")
    served = _handler(lab_server)
    served._serve_static("/index.html")

    assert _status_and_body(refused) == (404, b"")
    status, body = _status_and_body(served)
    assert status == 200
    assert body == (lab_server.STATIC_DIR / "index.html").read_bytes()


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


def test_json_body_reader_returns_the_posted_object(lab_server):
    """A well-formed JSON object is returned as a dict."""
    body = json.dumps({"running": True, "interval_ms": 250}).encode("utf-8")
    handler = _handler(
        lab_server, headers={"Content-Length": str(len(body))}, body=body
    )

    assert handler._read_json_body() == {"running": True, "interval_ms": 250}


@pytest.mark.parametrize(
    ("content_length", "body"),
    [
        (None, b'{"a": 1}'),
        ("0", b""),
        ("abc", b'{"a": 1}'),
        ("-1", b'{"a": 1}'),
        ("9", b"not json!"),
        ("6", b"[1, 2]"),
        ("4", b"null"),
        ("3", b'"x"'),
        ("3", b"\xff\xfe\xfd"),
        ("4000", b"[" * 2000 + b"]" * 2000),
    ],
    ids=[
        "no-length",
        "zero-length",
        "non-numeric-length",
        "negative-length",
        "invalid-json",
        "json-list",
        "json-null",
        "json-string",
        "invalid-utf8",
        "deep-nesting",
    ],
)
def test_json_body_reader_turns_malformed_requests_into_empty_dict(
    lab_server, content_length, body
):
    """Whatever the client sends, the reader returns a dict and never raises."""
    headers = {} if content_length is None else {"Content-Length": content_length}
    handler = _handler(lab_server, headers=headers, body=body)

    assert handler._read_json_body() == {}


def test_json_body_reader_does_not_read_oversized_bodies(lab_server):
    """A declared length above the limit is refused before reading anything."""
    declared = lab_server.MAX_BODY_BYTES + 1
    handler = _handler(
        lab_server,
        headers={"Content-Length": str(declared)},
        body=b'{"a": 1}',
    )

    assert handler._read_json_body() == {}
    assert handler.rfile.tell() == 0


# ---------------------------------------------------------------------------
# Cross-site requests
# ---------------------------------------------------------------------------

TRUSTED_HEADERS = [
    {},
    {"Host": "127.0.0.1:8767"},
    {"Host": "127.0.0.1:8767", "Origin": "http://127.0.0.1:8767"},
    {"Host": "localhost:8767", "Origin": "http://localhost:8767"},
    {"Host": "[::1]:8767", "Origin": "http://[::1]:8767"},
]
UNTRUSTED_HEADERS = [
    {"Host": "127.0.0.1:8767", "Origin": "http://evil.example"},
    {"Host": "127.0.0.1:8767", "Origin": "http://127.0.0.1:9999"},
    {"Host": "127.0.0.1:8767", "Origin": "null"},
    {"Origin": "http://127.0.0.1:8767"},
    {"Host": "evil.example:8767"},
    {"Host": "evil.example:8767", "Origin": "http://evil.example:8767"},
    {"Host": "127.0.0.1.evil.example"},
]


@pytest.mark.parametrize("headers", TRUSTED_HEADERS, ids=repr)
def test_same_origin_and_non_browser_requests_are_trusted(lab_server, headers):
    """The lab's own page and plain scripts keep working."""
    assert _handler(lab_server, headers=headers)._is_trusted_request()


@pytest.mark.parametrize("headers", UNTRUSTED_HEADERS, ids=repr)
def test_cross_site_and_rebound_requests_are_refused(lab_server, headers):
    """A foreign Origin or a non-loopback Host never reaches the simulation."""
    assert not _handler(lab_server, headers=headers)._is_trusted_request()


def test_cross_site_post_is_answered_403_and_leaves_the_state_alone(lab_server):
    """A page on another site cannot reset a running lab."""
    before = lab_server.SIM_STATE
    handler = _handler(
        lab_server,
        headers={"Host": "127.0.0.1:8767", "Origin": "http://evil.example"},
    )
    handler.path = "/api/reset"
    handler.command = "POST"

    handler.do_POST()

    status, body = _status_and_body(handler)
    assert status == 403
    assert json.loads(body) == {"error": "Cross-origin request refused"}
    assert lab_server.SIM_STATE is before


def test_cross_site_get_is_answered_403(lab_server):
    """A DNS-rebound page cannot read the lab state either."""
    handler = _handler(lab_server, headers={"Host": "evil.example:8767"})
    handler.path = "/api/state"

    handler.do_GET()

    assert _status_and_body(handler)[0] == 403


def test_lab_sends_no_wildcard_cors_header(lab_server):
    """Without Access-Control-Allow-Origin, other sites cannot read responses."""
    handler = _handler(lab_server)
    handler._send_json({"ok": True})

    assert b"Access-Control" not in handler.wfile.getvalue()
    assert not hasattr(lab_server._Handler, "do_OPTIONS")


def test_lab_page_calls_its_own_origin(lab_server):
    """The UI uses relative API paths, so it works from localhost too."""
    app_js = (lab_server.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert 'const API = "";' in app_js
    assert "http://127.0.0.1" not in app_js


# ---------------------------------------------------------------------------
# strategy_game (fixed file allowlist, same network-facing rules)
# ---------------------------------------------------------------------------

STRATEGY_GAME = "examples.core_only_labs.strategy_game.web_server"


@pytest.fixture
def strategy_game() -> ModuleType:
    module = importlib.import_module(STRATEGY_GAME)
    original_state = module.GAME_STATE
    yield module
    module.GAME_STATE = original_state


def _strategy_handler(module, *, path, headers=None, body=b""):
    handler = module.StrategyGameHandler.__new__(module.StrategyGameHandler)
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.headers = dict(headers or {})
    handler.request_version = "HTTP/1.1"
    handler.requestline = f"POST {path} HTTP/1.1"
    handler.command = "POST"
    handler.path = path
    handler.client_address = ("127.0.0.1", 0)
    handler.close_connection = True
    return handler


@pytest.mark.parametrize("headers", UNTRUSTED_HEADERS, ids=repr)
def test_strategy_game_refuses_cross_site_posts(strategy_game, headers):
    before = strategy_game.GAME_STATE
    handler = _strategy_handler(strategy_game, path="/api/reset", headers=headers)

    handler.do_POST()

    assert _status_and_body(handler)[0] == 403
    assert strategy_game.GAME_STATE is before


@pytest.mark.parametrize(
    ("content_length", "body"),
    [("abc", b"{}"), ("-1", b"{}"), ("6", b"[1, 2]"), ("9", b"not json!")],
    ids=["non-numeric-length", "negative-length", "json-list", "invalid-json"],
)
def test_strategy_game_answers_400_on_malformed_bodies(
    strategy_game, content_length, body
):
    """A malformed body is a client error, not an exception in the handler."""
    before = strategy_game.GAME_STATE
    handler = _strategy_handler(
        strategy_game,
        path="/api/reset",
        headers={"Content-Length": content_length},
        body=body,
    )

    handler.do_POST()

    assert _status_and_body(handler)[0] == 400
    assert strategy_game.GAME_STATE is before


class _RecordingLock:
    """Lock stand-in recording whether GAME_STATE was touched while held."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.acquisitions = 0

    def __enter__(self):
        self._lock.acquire()
        self.acquisitions += 1
        return self

    def __exit__(self, *exc_info):
        self._lock.release()


@pytest.mark.parametrize("path", ["/api/reset", "/api/state"])
def test_strategy_game_touches_its_state_under_the_lock(
    strategy_game, monkeypatch, path
):
    """Request threads must not read or replace GAME_STATE without the lock."""
    lock = _RecordingLock()
    monkeypatch.setattr(strategy_game, "_state_lock", lock)
    handler = _strategy_handler(strategy_game, path=path)

    if path == "/api/state":
        handler.do_GET()
    else:
        handler.do_POST()

    assert _status_and_body(handler)[0] == 200
    assert lock.acquisitions == 1
