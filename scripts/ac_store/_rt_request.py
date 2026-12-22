"""
MODULE: scripts/ac_store/_rt_request.py
GOAL: Parse and validate a test-run request and turn it into the list of pytest
    arguments, naming each failure before any test session starts (TQ-700g-1-ii).
BUSINESS CONTEXT: A malformed request or an unreadable AC store must produce an
    answer that says why, not a traceback or an empty output, so a graph node
    can branch on the reason.
ARCHITECTURE: ``parse_request`` raises ``RequestError`` carrying the closed
    reason (request_invalid or ac_store_unreadable) and a plain-words cause.
    An AC-id request is resolved (by ``_rt_scope``) to the exact test node ids
    whose ``covers:`` tag names one of the ids, scanned under the test root.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import _rt_scope as sc

logger = logging.getLogger(__name__)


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
    refresh_layout: bool = False  # TQ-700d-3-i: rebuild a stale prepared copy instead of refusing
    code_root: Path | None = None  # TQ-700d-4: a named altered copy whose scripts/ the tests import
    compare_base: str | None = None  # TQ-700b-1: compare the current tree against this base ref
    base_answer: Path | None = None  # TQ-700b-2: a recorded base run answer to compare against
    interpreter_root: Path | None = None  # TQ-700b-2: resolve the interpreter here, not in test_root


def _parser() -> argparse.ArgumentParser:
    """The request's argument parser (no help option: stdout carries only the answer)."""
    parser = _Parser(prog="run_tests.py", add_help=False)
    parser.add_argument("--test-root")  # checked in parse_request so unknown options are named first
    parser.add_argument("--ac-root")
    parser.add_argument("--ac-ids", nargs="+", default=[])
    parser.add_argument("--paths", nargs="+", default=[])
    parser.add_argument("--budget-seconds", type=float)
    parser.add_argument("--refresh-layout", action="store_true")
    parser.add_argument("--code-root")
    parser.add_argument("--compare-base")
    parser.add_argument("--base-answer")
    return parser


def load_recorded(path: Path) -> dict:
    """The recorded base run answer in *path* (one JSON object), or ``request_invalid``."""
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("recorded base answer %s cannot be read: %s", path, exc)
        raise RequestError("request_invalid",
                           f"invalid request: --base-answer {path} cannot be read: {exc}") from exc
    if not isinstance(recorded, dict):
        raise RequestError("request_invalid", f"invalid request: --base-answer {path} is not one object")
    return recorded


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
    code_root = Path(ns.code_root) if ns.code_root else None
    if code_root is not None and not code_root.is_dir():
        raise RequestError("request_invalid", f"invalid request: --code-root {code_root} is not a directory")
    if ns.base_answer and ns.compare_base:
        raise RequestError("request_invalid",
                           "invalid request: give --compare-base or --base-answer, not both")
    return Request(test_root, Path(ns.ac_root) if ns.ac_root else None, ns.ac_ids, ns.paths,
                   ns.budget_seconds, ns.refresh_layout, code_root, ns.compare_base or None,
                   Path(ns.base_answer) if ns.base_answer else None)


def check_ac_store(ac_root: Path) -> None:
    """Raise ``ac_store_unreadable`` unless *ac_root* is a readable directory."""
    try:
        next(iter(ac_root.iterdir()), None)
    except OSError as exc:
        logger.warning("AC store %s cannot be read: %s", ac_root, exc)
        raise RequestError("ac_store_unreadable", f"the AC store {ac_root} cannot be read: {exc}") from exc


def selection(request: Request) -> list[str]:
    """The pytest arguments for *request*: the linked node ids of an AC set (empty when none)."""
    if request.ac_ids:
        if request.ac_root is None:
            raise RequestError("request_invalid", "invalid request: --ac-ids needs --ac-root")
        check_ac_store(request.ac_root)
        return sc.linked_nodeids(request.test_root, set(request.ac_ids))
    return list(request.paths)


def opt_in_args(request: Request, selected: list[str]) -> list[str]:
    """Manual opt-in for an AC-scoped run only; path and full requests keep the suite's deselection."""
    return sc.manual_opt_in(selected) if request.ac_ids else []


def budget_for(request: Request, file_count: int) -> float:
    """The time budget: the requested one exactly, else done_proof's file-count-scaled budget.

    done_proof is imported here (not at module load) so a request that names its own budget
    never pays for that import (TQ-700e-2-ii).
    """
    if request.budget_seconds is not None:
        return request.budget_seconds
    import done_proof

    return done_proof._resolve_pytest_timeout_seconds([Path()] * max(file_count, 1))


def scope_kind(request: Request) -> str:
    """The scope kind: ac_ids, paths, or full."""
    return "ac_ids" if request.ac_ids else "paths" if request.paths else "full"


def scope_of(request: Request, nodeids: list[str]) -> dict:
    """The scope for the answer, from *nodeids* (the resolved or collected ones)."""
    return sc.resolved_scope(scope_kind(request), request.ac_ids or request.paths, nodeids)
