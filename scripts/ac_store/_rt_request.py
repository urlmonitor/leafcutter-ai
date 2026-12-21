"""
MODULE: scripts/ac_store/_rt_request.py
GOAL: Parse and validate a test-run request and turn it into the list of pytest
    arguments, naming each failure before any test session starts (TQ-700g-1-ii).
BUSINESS CONTEXT: A malformed request or an unreadable AC store must produce an
    answer that says why, not a traceback or an empty output, so a graph node
    can branch on the reason.
ARCHITECTURE: ``parse_request`` raises ``RequestError`` carrying the closed
    reason (request_invalid or ac_store_unreadable) and a plain-words cause.
    An AC-id request is resolved to the test files whose ``covers:`` tag names
    one of the ids, scanned under the test root.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import argparse
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_COVERS_RE = re.compile(r"(?:#|//)\s*covers:\s*([^\n]+)")
_SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__", ".tox"})
_FLOOR_SECONDS = 120.0
_PER_FILE_SECONDS = 30.0


class RequestError(Exception):
    """A request the step cannot carry out; ``reason`` is one of the closed reasons."""

    def __init__(self, reason: str, cause: str):
        super().__init__(cause)
        self.reason = reason
        self.cause = cause


class _Parser(argparse.ArgumentParser):
    """Argument parser that raises instead of printing usage and exiting."""

    def error(self, message):
        raise RequestError("request_invalid", f"invalid request: {message}")


@dataclass
class Request:
    """A validated request: where to run, what to select, and the time budget."""

    test_root: Path
    ac_root: Path | None = None
    ac_ids: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    budget_seconds: float | None = None


def _parser() -> argparse.ArgumentParser:
    """The request's argument parser (no help option: stdout carries only the answer)."""
    parser = _Parser(prog="run_tests.py", add_help=False)
    parser.add_argument("--test-root")  # checked in parse_request so unknown options are named first
    parser.add_argument("--ac-root")
    parser.add_argument("--ac-ids", nargs="+", default=[])
    parser.add_argument("--paths", nargs="+", default=[])
    parser.add_argument("--budget-seconds", type=float)
    return parser


def parse_request(argv: list[str]) -> Request:
    """Parse *argv* into a :class:`Request`, or raise :class:`RequestError`."""
    ns = _parser().parse_args(argv)
    if not ns.test_root:
        raise RequestError("request_invalid", "invalid request: --test-root is required")
    if ns.ac_ids and ns.paths:
        raise RequestError("request_invalid", "invalid request: give --ac-ids or --paths, not both")
    if ns.ac_ids and not ns.ac_root:
        raise RequestError("request_invalid", "invalid request: --ac-ids needs --ac-root")
    if ns.budget_seconds is not None and ns.budget_seconds <= 0:
        raise RequestError("request_invalid", "invalid request: --budget-seconds must be positive")
    test_root = Path(ns.test_root)
    if not test_root.is_dir():
        raise RequestError("request_invalid", f"invalid request: --test-root {test_root} is not a directory")
    return Request(test_root, Path(ns.ac_root) if ns.ac_root else None, ns.ac_ids, ns.paths,
                   ns.budget_seconds)


def check_ac_store(ac_root: Path) -> None:
    """Raise ``ac_store_unreadable`` unless *ac_root* is a readable directory."""
    try:
        next(iter(ac_root.iterdir()), None)
    except OSError as exc:
        logger.warning("AC store %s cannot be read: %s", ac_root, exc)
        raise RequestError("ac_store_unreadable", f"the AC store {ac_root} cannot be read: {exc}") from exc


def _files_covering(test_root: Path, ac_ids: set[str]) -> list[str]:
    """Test files (relative to *test_root*) whose covers tag names one of *ac_ids*."""
    found: list[str] = []
    for path in sorted(test_root.rglob("test_*.py")):
        if _SKIP_DIRS.intersection(path.relative_to(test_root).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("cannot read %s while resolving AC ids: %s", path, exc)
            continue
        tagged = {t for m in _COVERS_RE.finditer(text) for t in re.split(r"[\s,]+", m.group(1)) if t}
        if tagged & ac_ids:
            found.append(path.relative_to(test_root).as_posix())
    return found


def selection(request: Request) -> list[str]:
    """The pytest path arguments for *request*; empty for an AC set linking no test."""
    if request.ac_ids:
        if request.ac_root is None:
            raise RequestError("request_invalid", "invalid request: --ac-ids needs --ac-root")
        check_ac_store(request.ac_root)
        return _files_covering(request.test_root, set(request.ac_ids))
    return list(request.paths)


def budget_for(request: Request, file_count: int) -> float:
    """The time budget: the requested one, else a floor plus an allowance per file."""
    if request.budget_seconds is not None:
        return request.budget_seconds
    return _FLOOR_SECONDS + _PER_FILE_SECONDS * max(file_count, 1)


def scope_of(request: Request, files: list[str]) -> dict:
    """The scope as resolved, for the answer."""
    kind = "ac_ids" if request.ac_ids else "paths" if request.paths else "suite"
    return {"kind": kind, "ac_ids": list(request.ac_ids), "paths": list(request.paths),
            "files": files}
