"""
MODULE: kernel.graphs.run_index.probe
GOAL: Say whether the derived run index can be asked, and if not, why.
BUSINESS CONTEXT: DK-900e-2-iii. A missing index must never look like a project without runs, so
    the answer names the reason and has no run count and no run list.
ARCHITECTURE: The only run-control code that contacts Neo4j (ADR-084 A2.2 to A2.4); the run list
    never imports it. It reads the config file itself, because kernel.config is not part of an
    install. Every contact runs in a thread that is given up after a fixed time: a name lookup
    has no time limit of its own.
"""

# criterion: DK-900e-2-iii
from __future__ import annotations

import json
import logging
import os
import re
import socket
from collections.abc import Callable
from multiprocessing.pool import ThreadPool
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG = ("config", "kernel_config.default.json")
_OVERRIDE_VARIABLE = "LEAFCUTTER_KERNEL_CONFIG"
_BACKENDS = {"none": False, "neo4j": True}  # any other word is a fault of the config
_BOLT_PORT = 7687
# With its start-up and the import of the driver the command must answer within 2 seconds.
_CONNECT_SECONDS = 1.0
_DRIVER_SECONDS = 0.6
_IMPORT_SECONDS = 10.0  # only against an import that hangs
# One of the addresses a name stands for: Windows needs 2 s to refuse ::1 for "localhost".
_ATTEMPT_SECONDS = 0.4


class _ConfigUnreadable(Exception):
    """The kernel config cannot say whether an index is configured."""


def _settings(install_root: Path) -> tuple[str, tuple[str, str] | None] | None:
    """Return the index's address and login from the kernel config, or None when it names none.

    Raises:
        _ConfigUnreadable: If a config file cannot be read or its knowledge section is invalid.
    """
    paths = [Path(install_root).joinpath(*_DEFAULT_CONFIG)]
    if os.environ.get(_OVERRIDE_VARIABLE):
        paths.append(Path(os.environ[_OVERRIDE_VARIABLE]))
    knowledge: dict[str, Any] = {}
    path = paths[0]
    try:
        for path in paths:
            section = json.loads(path.read_text(encoding="utf-8")).get("knowledge", {})
            knowledge = knowledge | section  # refuses anything but an object, unlike update()
        if not _BACKENDS[knowledge["backend"]]:
            return None
        address, user, password = (
            os.environ.get(knowledge[f"neo4j_{name}_env"], "").strip()
            for name in ("uri", "username", "password"))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError) as exc:
        logger.warning("cannot use the kernel config %s: %s", path, type(exc).__name__)
        raise _ConfigUnreadable(str(path)) from exc
    return (address, (user, password) if user else None) if address else None


def _fault(contact: Callable[[], object], seconds: float) -> BaseException | None:
    """Run contact for at most the given time and return what went wrong, if anything."""
    failures: list[BaseException] = []
    pool = ThreadPool(1)  # its thread is a daemon: one that hangs does not keep the process
    ended = pool.apply_async(contact, error_callback=failures.append)
    pool.close()
    ended.wait(seconds)
    if not ended.ready():
        return TimeoutError()
    return failures[0] if failures else None


def _without_login(configured: str) -> tuple[str, str]:
    """Return the address to contact and the address to print, both without a login.

    The printed one ends before ? or #, where a password may stand too. An @ behind them may
    belong to a login with such a sign in it; then nothing behind the scheme is printed.
    """
    scheme, host, rest = re.findall(
        r"(?s)\A([\w+.-]*://)?(?:[^?#]*@)?([^?#]*)(.*)\Z", configured)[0]
    return scheme + host + rest, scheme if "@" in rest else scheme + host


def _load_driver() -> object:
    """Import the optional driver; only a configured index that listens needs it."""
    import neo4j

    return neo4j


def _connect(address: str) -> None:
    """Open and close one connection to the address."""
    parts = urlsplit(address)
    if not parts.hostname:
        raise ValueError(address)
    target = (parts.hostname, parts.port or _BOLT_PORT)
    socket.create_connection(target, timeout=_ATTEMPT_SECONDS).close()


def index_status(install_root: Path) -> dict[str, Any]:
    """Return the one status object of the derived run index. Writes nothing.

    Args:
        install_root: The deployed .leafcutter install root.

    Returns:
        dict: state, reason_code and reason, and the address when one is configured, without
        a login and without what follows ? or #.
    """
    try:
        settings = _settings(install_root)
    except _ConfigUnreadable as exc:
        return {"state": "unavailable", "reason_code": "config_unreadable",
                "reason": f"the kernel config cannot be used: {exc}"}
    if settings is None:
        return {"state": "unavailable", "reason_code": "disabled", "reason": "not configured"}
    configured, login = settings
    address, shown = _without_login(configured)

    def _unavailable(code: str, reason: str) -> dict[str, Any]:
        """Build the answer for a configured index that cannot be asked."""
        return {"state": "unavailable", "reason_code": code, "reason": reason,
                "address": shown}

    if _fault(lambda: _connect(address), _CONNECT_SECONDS):
        return _unavailable("unreachable", "not reachable")
    fault = _fault(_load_driver, _IMPORT_SECONDS)
    if isinstance(fault, ImportError):
        return _unavailable("driver_missing", "the neo4j driver is not installed")

    def _ask() -> None:
        """Let the driver talk to the server once; its own limits only end a given-up thread."""
        from neo4j import GraphDatabase

        with GraphDatabase.driver(
                address, auth=login, connection_timeout=2 * _DRIVER_SECONDS,
                connection_acquisition_timeout=2 * _DRIVER_SECONDS) as driver:
            driver.verify_connectivity()

    fault = fault or _fault(_ask, _DRIVER_SECONDS)
    if fault:
        return _unavailable("driver_failed", f"the driver reported {type(fault).__name__}")
    return {"state": "available", "reason_code": None, "reason": None, "address": shown}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: The status answer of the derived run index. (#DK-900e-2-iii)
# ====================================================================
