"""
MODULE: linkage_integrity_check
GOAL: Pre-pytest linkage-integrity check that flags dangling ``# covers:`` tags.
BUSINESS CONTEXT: A test tagged with an AC id absent from the AC store is
    enforced (fail-safe), but the dangling reference is a defect in its own
    right: the tag is a typo or points at a deleted AC.  This check turns the
    set of unresolved tags emitted by the pytest enforcement plugin
    (TQ-100b-1-ii) into a loud, non-zero failure that names each offender.
ARCHITECTURE: Reads ``{test_id, covers_tag}`` records either straight from the
    test tree with the done-proof tag reader (``--test-root``; what a pre-pytest
    run uses, since no pytest session has run yet) or from a JSON file (as
    produced by ``scripts.ac_store.pytest_ac_enforcement.unresolved_tag_records``),
    and re-resolves every tag against the AC store via
    :func:`scripts.ac_store.test_enforcement.build_ac_work_status_cache`
    (one read per invocation).  Exit 1 on a real violation; exit 0 when the
    set is clean.  An internal error (unreadable records file) is logged to
    stderr and fails open (exit 0) so it is never mistaken for a violation.

Usage:
    python -m scripts.ac_store.linkage_integrity_check --test-root T --ac-store-root S
    python -m scripts.ac_store.linkage_integrity_check --records F --ac-store-root S

Wiring this check into the pre-pytest gate is TQ-100c-2's, which owns the
linkage-integrity check surface.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.ac_store import test_enforcement


def find_dangling(records: list[dict], cache: dict[str, str]) -> list[dict]:
    """Return the records whose ``covers_tag`` resolves to no AC in *cache*.

    Args:
        records: ``{test_id, covers_tag}`` dicts.
        cache: AC id -> work_status mapping from the AC store.

    Returns:
        The subset of *records* whose tag is absent from *cache*.
    """
    return [r for r in records if r.get("covers_tag") not in cache]


def records_from_test_root(test_root: Path) -> list[dict]:
    """Return a ``{test_id, covers_tag}`` record per covers tag under *test_root*.

    Uses the done-proof tag reader, so the check and done-proof agree on what a
    tag is (tag position only; covers text inside a string literal is not a tag).

    Args:
        test_root: Root directory of the test tree.

    Returns:
        One record per tag; ``test_id`` is ``<file:line>::<function>``.
    """
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    from _done_proof_tag_scan import _scan_test_root_report  # noqa: PLC0415

    tags, _malformed, _unscannable = _scan_test_root_report(Path(test_root))
    return [
        {"test_id": f"{tag['location']}::{tag.get('function')}", "covers_tag": tag["ac_id"]}
        for tag in tags
    ]


def main(argv: list[str] | None = None) -> int:
    """Run the check; return the process exit status.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        1 when at least one dangling tag is found; 0 otherwise (including
        fail-open on an unreadable records file).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--test-root", help="Test tree to read covers tags from (pre-pytest).")
    source.add_argument("--records", help="JSON list of {test_id, covers_tag}.")
    parser.add_argument("--ac-store-root", required=True, help="AC store root directory.")
    args = parser.parse_args(argv)

    if args.test_root:
        if not Path(args.test_root).is_dir():
            print(f"ERROR: linkage_integrity_check: no test tree at {args.test_root}", file=sys.stderr)
            return 2
        records = records_from_test_root(Path(args.test_root))
        print(f"LINKAGE-INTEGRITY: read {len(records)} covers tag(s) under {args.test_root}")
    else:
        try:
            records = json.loads(Path(args.records).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"WARNING: linkage_integrity_check: cannot read records: {exc}", file=sys.stderr)
            return 0

    dangling = find_dangling(records, test_enforcement.build_ac_work_status_cache(args.ac_store_root))
    for rec in dangling:
        print(
            f"LINKAGE-INTEGRITY: {rec.get('test_id')} covers {rec.get('covers_tag')} "
            f"which is absent from the AC store (dangling reference)."
        )
    return 1 if dangling else 0


if __name__ == "__main__":
    sys.exit(main())
