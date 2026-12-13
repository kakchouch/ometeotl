"""Global pytest hooks for export audit artifact capture.

This test hook records serialization/export outputs so they can be audited under
local_lab/artifacts without changing each test individually.

Only the exports a test asks for are recorded: a wrapped call made from code
under ``tests/``. The calls the library makes itself (a ``to_dict`` nested in
another one, an id fingerprint computed from ``to_dict``) are part of the outer
artifact or of no export at all, and recording them flooded the folders with
one file per nested object.
"""

from __future__ import annotations

import functools
import importlib
import inspect
import pkgutil
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

from tests.ometeotl_core._artifact_utils import (
    GAME_TO_DICT_LAYER,
    NETWORKX_TO_DICT_LAYER,
    SHAPELY_TO_DICT_LAYER,
    artifact_stem,
    fallback_stem,
    write_json_artifact,
    write_text_artifact,
)

_CURRENT_TEST_NODEID = ""
_LAYER_COUNTERS: defaultdict[str, int] = defaultdict(int)
_TESTS_DIR = Path(__file__).resolve().parent


@functools.lru_cache(maxsize=None)
def _is_test_code(filename: str) -> bool:
    """Whether *filename* is a module under ``tests/`` (cached per file)."""
    return Path(filename).resolve().is_relative_to(_TESTS_DIR)


def _called_from_tests() -> bool:
    """Whether the wrapped call being recorded was made by test code.

    Called from a wrapper: one frame up is the wrapper, two frames up is the
    code that called the wrapped export.
    """
    frame = inspect.currentframe()
    caller = frame.f_back.f_back if frame and frame.f_back else None
    return caller is not None and _is_test_code(caller.f_code.co_filename)


def _safe_write_json(*, layer: str, name: str, payload: Any) -> None:
    """Write a JSON artifact, or a fallback describing why it failed, or nothing.

    Artifact writes are observational: no failure may reach the test. The
    fallback can fail for the same reason as the write (a path over Windows'
    260-character limit, a full disk), so it is guarded too.
    """
    try:
        write_json_artifact(layer=layer, name=name, payload=payload)
    except Exception as exc:  # never break tests on audit write
        try:
            # A short name: the write may have failed because its path was
            # too long, and a longer one would fail the same way.
            write_json_artifact(
                layer=layer,
                name=fallback_stem(name),
                payload={
                    "artifact": name,
                    "error": str(exc),
                    "payload_repr": repr(payload),
                },
            )
        except Exception:  # the fallback failed too: the artifact is lost
            pass


def _record_json_artifact(*, layer: str, label: str, payload: Any) -> None:
    if not _CURRENT_TEST_NODEID:
        return
    _LAYER_COUNTERS[layer] += 1
    counter = _LAYER_COUNTERS[layer]
    name = artifact_stem(_CURRENT_TEST_NODEID, label, counter)
    _safe_write_json(layer=layer, name=name, payload=payload)


def _record_text_artifact(
    *, layer: str, label: str, content: str, extension: str
) -> None:
    if not _CURRENT_TEST_NODEID:
        return
    _LAYER_COUNTERS[layer] += 1
    counter = _LAYER_COUNTERS[layer]
    name = artifact_stem(_CURRENT_TEST_NODEID, label, counter)
    try:
        write_text_artifact(
            layer=layer,
            name=name,
            content=content,
            extension=extension,
        )
    except Exception:
        # Artifact writes must stay observational and never impact test behavior.
        pass


def _wrap_method(
    cls: type[Any],
    method_name: str,
    layer: str,
) -> None:
    method = getattr(cls, method_name, None)
    if method is None or not callable(method):
        return
    if getattr(method, "__ometeotl_audit_wrapped__", False):
        return

    @functools.wraps(method)
    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = method(self, *args, **kwargs)
        if not _called_from_tests():
            return result
        _record_json_artifact(
            layer=layer,
            label=f"{cls.__name__}_{method_name}",
            payload=result,
        )
        return result

    wrapped.__ometeotl_audit_wrapped__ = True  # type: ignore[attr-defined]
    setattr(cls, method_name, wrapped)


def _wrap_function(module: Any, function_name: str, layer: str, extension: str) -> None:
    function = getattr(module, function_name, None)
    if function is None or not callable(function):
        return
    if getattr(function, "__ometeotl_audit_wrapped__", False):
        return

    @functools.wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        result = function(*args, **kwargs)
        if not _called_from_tests():
            return result
        if extension == "json":
            _record_text_artifact(
                layer=layer,
                label=function_name,
                content=str(result),
                extension="json",
            )
        elif extension == "yaml":
            _record_text_artifact(
                layer=layer,
                label=function_name,
                content=str(result),
                extension="yaml",
            )
        else:
            _record_json_artifact(
                layer=layer,
                label=function_name,
                payload=result,
            )
        return result

    wrapped.__ometeotl_audit_wrapped__ = True  # type: ignore[attr-defined]
    setattr(module, function_name, wrapped)


def _wrap_package_classes(
    package_name: str,
    exports: tuple[tuple[str, str], ...],
) -> None:
    """Wrap each ``(method, layer)`` of *exports* on every class of a package.

    Walks the modules of *package_name* and wraps the classes each one defines
    (not the ones it merely imports).
    """
    package = importlib.import_module(package_name)

    for module_info in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
        module = importlib.import_module(module_info.name)
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__:
                continue
            for method_name, layer in exports:
                _wrap_method(cls, method_name, layer)


def _install_model_export_wrappers() -> None:
    _wrap_package_classes(
        "ometeotl_core.model",
        (
            ("to_dict", "exports/model/to_dict"),
            ("to_llm_view", "exports/model/to_llm_view"),
        ),
    )


def _install_game_export_wrappers() -> None:
    _wrap_package_classes("ometeotl_core.game", (("to_dict", GAME_TO_DICT_LAYER),))


def _install_io_export_wrappers() -> None:
    io_module = importlib.import_module("ometeotl_core.io")
    _wrap_function(io_module, "world_to_json", "exports/io/world_to_json", "json")
    _wrap_function(io_module, "world_to_yaml", "exports/io/world_to_yaml", "yaml")
    _wrap_function(
        io_module, "world_to_llm_view", "exports/io/world_to_llm_view", "dict"
    )


# (adapter package, exported class, artifact layer) of every adapter export surface
_ADAPTER_EXPORTS = (
    ("ometeotl_adapters.spatial_shapely", "ShapelyGeometry", SHAPELY_TO_DICT_LAYER),
    ("ometeotl_adapters.networks_networkx", "NetworkXGraph", NETWORKX_TO_DICT_LAYER),
)


def _install_adapter_export_wrappers() -> None:
    """Register the export surfaces of the optional adapters that are installed.

    An adapter whose third-party library is absent cannot be imported and is
    skipped: the capture must never make Shapely, NetworkX (or any extra) a
    requirement.
    """
    for package, class_name, layer in _ADAPTER_EXPORTS:
        try:
            adapter = importlib.import_module(package)
        except ImportError:
            continue
        _wrap_method(
            getattr(adapter, class_name),
            "to_dict",
            layer,
        )


_install_model_export_wrappers()
_install_game_export_wrappers()
_install_io_export_wrappers()
_install_adapter_export_wrappers()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item):
    global _CURRENT_TEST_NODEID

    _CURRENT_TEST_NODEID = item.nodeid
    _LAYER_COUNTERS.clear()
    yield
    _CURRENT_TEST_NODEID = ""
