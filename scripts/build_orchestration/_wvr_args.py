"""
MODULE: scripts/build_orchestration/_wvr_args.py
GOAL: The command line of the shared wrong-version runner.
BUSINESS CONTEXT: TQ-500g-1-i. Split from ``wrong_version_runner`` to keep it within its size limit.
ARCHITECTURE: Builds the parser only; ``wrong_version_runner.main`` reads the result.
"""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(description="Shared wrong-version runner (TQ-500g-1)")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Apply, run and undo each wrong version; print one JSON verdict")
    run.add_argument("--ac-ids", default="")
    run.add_argument("--test-root", required=True)
    run.add_argument("--ac-root", required=True)
    run.add_argument("--base-ref", default="HEAD")
    run.add_argument("--alterations", default="")
    run.add_argument("--record", default=None, help="Ticket key the verdict record is written for.")
    rec = sub.add_parser("recover", help="Put back any file a cut-short run left altered")
    rec.add_argument("--test-root", default=None,
                     help="The worktree to recover in. Route steps always pass it; without it the process cwd is used.")
    return parser


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 23:44 [python-coder]: Moved out of the runner unchanged. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
