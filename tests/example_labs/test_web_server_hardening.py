"""Regression tests for the web servers shipped with the example labs.

Each lab keeps its own self-contained ``web_server.py``. They all expose the
same two network-facing helpers, and both must stay safe:

- ``_resolve_static_file`` only serves regular files inside the lab's ``web``
  directory (no ``..`` traversal, no absolute path);
- ``_read_json_body`` turns any malformed request body into ``{}`` instead of
  raising inside the handler.

The handlers are exercised directly, without opening a socket.
"""

from __future__ import annotations

import importlib
import io
import json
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
