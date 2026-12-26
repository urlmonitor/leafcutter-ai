"""
MODULE: scripts/ac_store/close_finished_parents.py
GOAL: Command that closes one named parent requirement (--parent, ACD-600c-1), or
    climbs from finished records towards the goal (--from, ACD-600c-2), and says
    why not for every parent left open.
BUSINESS CONTEXT: The build routes ask by name; marking a child done never marks
    its parent by itself (ACS-1800e-4).
ARCHITECTURE: Thin command over scripts/ac_store/parent_rollup.py. Prints exactly
    one JSON object on stdout with the keys closed, would_close, already_done,
    not_closed and error. Exit 0 the parent was judged or the climb ran, 1 nothing could be judged
    or an exception ended the run (parents closed before it stay listed), 2 wrong arguments.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import sys
from pathlib import Path

from parent_rollup import close_parent, roll_up

logger = logging.getLogger(__name__)


def _empty_answer() -> dict:
    """Build the answer object with nothing judged.

    Returns:
        The five answer keys, empty.
    """
    return {"closed": [], "would_close": [], "already_done": [], "not_closed": [], "error": None}


def _id_list(value: str) -> list[str]:
    """Split a comma-separated id list; an empty value is an empty list."""
    return [item.strip() for item in value.split(",") if item.strip()]


def _judge(args: argparse.Namespace) -> dict:
    """Run the roll-up the arguments ask for and build the answer.

    Args:
        args: The parsed arguments.

    Returns:
        The answer object; ``error`` is set when the run failed, and what a climb
        gathered before the failure stays in it.
    """
    answer = _empty_answer()
    ac_root, test_root = Path(args.ac_root), Path(args.test_root)
    for label, root in (("AC root", ac_root), ("test root", test_root)):
        if not root.is_dir():
            answer["error"] = f"{label} not found: {root}"
            return answer
    try:
        # stdout carries the answer only; anything printed on the way goes to stderr.
        with contextlib.redirect_stdout(sys.stderr):
            if args.parent is not None:
                entry = close_parent(args.parent, ac_root=ac_root, test_root=test_root)
            else:
                only = None if args.only is None else frozenset(_id_list(args.only))
                return roll_up(
                    _id_list(args.from_ids),
                    ac_root=ac_root,
                    test_root=test_root,
                    report_only=args.report_only,
                    only=only,
                )
    except Exception as exc:
        # The command boundary: whatever failed, the caller still gets its JSON answer.
        logger.exception("close_finished_parents: the run failed")
        answer = getattr(exc, "partial_answer", answer)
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
        0 when the judgement ran, 1 when it failed.
    """
    parser = argparse.ArgumentParser(description="Close finished parent requirements.")
    parser.add_argument("--ac-root", required=True, metavar="DIR")
    parser.add_argument("--test-root", required=True, metavar="DIR")
    start = parser.add_mutually_exclusive_group(required=True)
    start.add_argument("--parent", metavar="ID")
    start.add_argument("--from", dest="from_ids", metavar="ID[,ID...]")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--only", metavar="ID[,ID...]")
    args = parser.parse_args(argv)
    if args.parent is not None and (args.report_only or args.only is not None):
        parser.error("--report-only and --only need --from")
    answer = _judge(args)
    print(json.dumps(answer))
    return 1 if answer["error"] else 0


if __name__ == "__main__":
    sys.exit(main())

# DECISION HISTORY
# ================================================================================
# - 2026-12-24 12:00 [python-coder]: Created the command over parent_rollup (ACD-600c-1). (#TICKETLESS reason=acd-600c-1-ac-driven-no-ticket-file)
# - 2026-12-24 14:00 [python-coder]: Any exception now ends in the JSON answer with error set, not only OSError. (#TICKETLESS reason=acd-600c-1-review-fix)
# - 2026-12-24 16:00 [python-coder]: Added --from, --report-only and --only (ACD-600c-2). (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
# - 2026-12-24 20:00 [python-coder]: An exception mid-climb keeps the parents already closed in the answer. (#TICKETLESS reason=acd-600c-2-second-review-fix)
