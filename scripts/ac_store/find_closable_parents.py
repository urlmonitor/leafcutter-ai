"""
MODULE: scripts/ac_store/find_closable_parents.py
GOAL: Name every closable parent requirement in the store, say how many open
    parents were judged and which could not be, and change nothing (ACD-600c-5,
    ACD-600c-5-i).
BUSINESS CONTEXT: Other routes can leave a parent open although everything
    beneath it is finished. This is a report, not a gate: no commit and no CI job
    depends on what it finds.
ARCHITECTURE: Thin command over scripts/ac_store/parent_rollup.py, which alone
    decides what is closable; one ProofRun serves the whole run. Plain text on
    stdout, progress on stderr. Exit 0 parents were judged, 1 nothing could be
    judged, 2 wrong arguments. Has no option that writes or closes.

DOC_LINKS:
  - docs/how-to/done-proof-enforcement.md
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

import yaml

from _proof_run import ProofRun
from parent_rollup import judge_parent, open_parents


def _judge_all(run: ProofRun) -> list[dict]:
    """Judge every open parent, counting a closable one as done for those above.

    Args:
        run: What this run has read.

    Returns:
        The entries of ``judge_parent``, deepest level first.
    """
    entries: list[dict] = []
    closable: set[str] = set()
    parents = open_parents(run)
    for number, parent_id in enumerate(parents, start=1):
        print(f"judging {parent_id} ({number}/{len(parents)})", file=sys.stderr)
        entry = judge_parent(
            parent_id,
            ac_root=run.ac_root,
            test_root=run.test_root,
            assumed_done=frozenset(closable),
            proof_run=run,
        )
        if entry["outcome"] == "would_close":
            entry["follows"] = [i for i in entry["closes_with"] if i in closable]
            closable.add(parent_id)
        entries.append(entry)
    return entries


def _report(run: ProofRun, entries: list[dict]) -> int:
    """Print what was found.

    Args:
        run: What this run has read.
        entries: The judged entries of every open parent.

    Returns:
        The exit code: 1 when nothing could be judged, else 0.
    """
    closable = [e for e in entries if e["outcome"] == "would_close"]
    unjudged = [e for e in entries if e.get("reason_code") == "record_unreadable"]
    judged = len(entries) - len(unjudged)
    failed = not judged and (bool(unjudged) or len(run.unreadable()) == len(run.paths))
    for entry in closable:
        follows = ", ".join(entry["follows"])
        suffix = f" (follows once {follows} is closed)" if follows else ""
        print(f"closable: {entry['id']} {entry['path']}{suffix}")
    for entry in unjudged:
        print(f"not judged: {entry['id']} {entry['path']}: {entry['reason']}")
    for path in run.unreadable():
        name = path.relative_to(run.ac_root).as_posix()
        print(f"unreadable record: {name}: {run.error_of(path)}")
    if failed:
        print("Could not judge any parent: the records could not be read.")
    elif not closable:
        print("No judged parent is closable.")
    print(f"Open parents judged: {judged}")
    print(f"Open parents not judged: {len(unjudged)}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list (defaults to sys.argv[1:] when None).

    Returns:
        0 when parents were judged, 1 when nothing could be judged.
    """
    parser = argparse.ArgumentParser(description="Name every closable parent requirement.")
    parser.add_argument("--ac-root", default="docs/acceptance-criteria", metavar="DIR")
    parser.add_argument("--test-root", default=".", metavar="DIR")
    args = parser.parse_args(argv)
    try:
        # Whatever the proof prints on the way is progress, not part of the report.
        with contextlib.redirect_stdout(sys.stderr):
            run = ProofRun(ac_root=Path(args.ac_root), test_root=Path(args.test_root))
            entries = _judge_all(run)
        return _report(run, entries)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"WARNING: find_closable_parents: could not judge any parent: {exc}", file=sys.stderr)
        print(f"Could not judge any parent: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

# DECISION HISTORY
# ================================================================================
# - 2026-12-24 23:00 [python-coder]: Created the read-only check over parent_rollup (ACD-600c-5, -5-i). (#TICKETLESS reason=acd-600c-5-ac-driven-no-ticket-file)
