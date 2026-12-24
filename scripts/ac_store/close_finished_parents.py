"""
MODULE: scripts/ac_store/close_finished_parents.py
GOAL: Command that closes one named parent requirement when everything beneath it
    is proven finished, and otherwise says why not (ACD-600c-1).
BUSINESS CONTEXT: The build routes ask by name; marking a child done never marks
    its parent by itself (ACS-1800e-4).
ARCHITECTURE: Thin command over scripts/ac_store/parent_rollup.py. Prints exactly
    one JSON object on stdout with the keys closed, would_close, already_done,
    not_closed and error. Exit 0 the parent was judged, 1 nothing could be judged
    (also after any exception on the way), 2 wrong arguments.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import sys
from pathlib import Path

from parent_rollup import close_parent

logger = logging.getLogger(__name__)


def _empty_answer() -> dict:
    """Build the answer object with nothing judged.

    Returns:
        The five answer keys, empty.
    """
    return {"closed": [], "would_close": [], "already_done": [], "not_closed": [], "error": None}


def _judge(parent_id: str, ac_root: Path, test_root: Path) -> dict:
    """Run the roll-up for one parent and place its entry in the answer.

    Args:
        parent_id: The parent's AC id.
        ac_root: The AC store directory.
        test_root: The test tree.

    Returns:
        The answer object; ``error`` is set when nothing could be judged.
    """
    answer = _empty_answer()
    for label, root in (("AC root", ac_root), ("test root", test_root)):
        if not root.is_dir():
            answer["error"] = f"{label} not found: {root}"
            return answer
    try:
        # stdout carries the answer only; anything printed on the way goes to stderr.
        with contextlib.redirect_stdout(sys.stderr):
            entry = close_parent(parent_id, ac_root=ac_root, test_root=test_root)
    except Exception as exc:
        # The command boundary: whatever failed, the caller still gets its JSON answer.
        logger.exception("close_finished_parents: %s could not be judged", parent_id)
        answer["error"] = f"{type(exc).__name__}: {exc}"
        return answer
    outcome = entry.pop("outcome")
    answer[outcome].append(entry["id"] if outcome == "already_done" else entry)
    return answer


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list (defaults to sys.argv[1:] when None).

    Returns:
        0 when the parent was judged, 1 when nothing could be judged.
    """
    parser = argparse.ArgumentParser(description="Close a finished parent requirement.")
    parser.add_argument("--ac-root", required=True, metavar="DIR")
    parser.add_argument("--test-root", required=True, metavar="DIR")
    parser.add_argument("--parent", required=True, metavar="ID")
    args = parser.parse_args(argv)
    answer = _judge(args.parent, Path(args.ac_root), Path(args.test_root))
    print(json.dumps(answer))
    return 1 if answer["error"] else 0


if __name__ == "__main__":
    sys.exit(main())

# DECISION HISTORY
# ================================================================================
# - 2026-12-24 12:00 [python-coder]: Created the command over parent_rollup (ACD-600c-1). (#TICKETLESS reason=acd-600c-1-ac-driven-no-ticket-file)
# - 2026-12-24 14:00 [python-coder]: Any exception now ends in the JSON answer with error set, not only OSError. (#TICKETLESS reason=acd-600c-1-review-fix)
