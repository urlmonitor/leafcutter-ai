"""
MODULE: scripts/ac_store/_rt_scope.py
GOAL: Resolve an AC-id request to the exact linked tests, opt linked manual
    tests in, and describe the scope as resolved, not as requested
    (TQ-700a-1, TQ-700a-1-i).
BUSINESS CONTEXT: A scoped run is never a verdict on the whole change, so the
    answer must say which files and tests it really covered. A scope that only
    repeats the request text hides a wrong link lookup.
ARCHITECTURE: Linking reuses the store's one covers-tag rule
    (``test_enforcement.read_tag_lines`` / ``COVERS_TAG_RE`` /
    ``covers_ids_from_match``); no second tag grammar lives here. Each tag line
    is attributed to the innermost test function whose lines hold it. The
    manual opt-in is ``_done_proof_phase_helpers._manual_opt_in_args``, imported,
    so the step and the done-proof oracle agree. ``resolved_scope`` builds the
    answer's scope from the node ids pytest collected.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path

from _done_proof_phase_helpers import _manual_opt_in_args
from test_enforcement import COVERS_TAG_RE, covers_ids_from_match, read_tag_lines

logger = logging.getLogger(__name__)

_SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__", ".tox"})


def _test_defs(tree: ast.AST) -> list[tuple[int, int, str]]:
    """``(first_line, last_line, nodeid_tail)`` of every test function, classes included."""
    found: list[tuple[int, int, str]] = []

    def walk(body: list, chain: tuple[str, ...]) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                walk(node.body, (*chain, node.name))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                found.append((first, node.end_lineno or node.lineno, "::".join((*chain, node.name))))

    walk(tree.body, ())
    return found


def _linked_in_source(source: str, ac_ids: set[str]) -> list[str]:
    """Node-id tails of the test functions of *source* whose covers tag names one of *ac_ids*."""
    tags = read_tag_lines(source).lines
    defs = _test_defs(ast.parse(source))
    linked: list[str] = []
    for lineno, text in tags.items():
        match = COVERS_TAG_RE.search(text)
        if match is None or not ac_ids.intersection(covers_ids_from_match(text, match)):
            continue
        inside = [d for d in defs if d[0] <= lineno <= d[1]]
        if inside:
            tail = min(inside, key=lambda d: d[1] - d[0])[2]
            if tail not in linked:
                linked.append(tail)
    return linked


def linked_nodeids(test_root: Path, ac_ids: set[str]) -> list[str]:
    """Node ids (relative to *test_root*) of the tests whose covers tag names one of *ac_ids*."""
    nodeids: list[str] = []
    for path in sorted(test_root.rglob("test_*.py")):
        rel = path.relative_to(test_root)
        if _SKIP_DIRS.intersection(rel.parts):
            continue
        try:
            source = path.read_text(encoding="utf-8")
            tails = _linked_in_source(source, ac_ids)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as exc:
            logger.warning("cannot read %s while resolving AC ids: %s", path, exc)
            continue
        nodeids.extend(f"{rel.as_posix()}::{tail}" for tail in tails)
    return nodeids


def manual_opt_in(selected: list[str]) -> list[str]:
    """The done-proof opt-in for the linked test functions among *selected* node ids."""
    names = [n.split("::")[-1].split("[")[0] for n in selected if "::" in n]
    return _manual_opt_in_args(tuple(names))


def file_count(selected: list[str]) -> int:
    """How many distinct files the pytest arguments *selected* reach."""
    return len({s.split("::")[0] for s in selected})


def resolved_scope(kind: str, requested: list[str], nodeids: list[str]) -> dict:
    """The answer's scope: what the run resolved to (files and node ids), beside the request."""
    files = sorted({n.split("::")[0] for n in nodeids})
    return {"kind": kind, "requested": list(requested), "files": files, "nodeids": list(nodeids)}
