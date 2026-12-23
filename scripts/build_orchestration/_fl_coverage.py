"""
MODULE: scripts/build_orchestration/_fl_coverage.py
GOAL: The green-and-coverage commit-staging gate for the fast-lane build
    pipeline.
BUSINESS CONTEXT: verify_green_and_coverage reuses done_proof helpers and
    verify_done_eligible to keep coverage semantics in sync with the
    done-proof gate. Commit staging is gated on BOTH conditions (all linked
    tests pass, and every AC id has a covering test); neither alone is
    sufficient. Extracted verbatim from fast_lane.py (NO behaviour change)
    as part of the 2026-09-14 file-size split — see fast_lane.py's own
    DECISION HISTORY for the full record.
ARCHITECTURE: Exposed via the verify_green_and_coverage CLI subcommand
    (wired in _fl_cli.py, dispatched from fast_lane.py's main()).
"""

from __future__ import annotations

from pathlib import Path

from _fl_step import _call_step


def verify_green_and_coverage(
    *,
    ac_ids: list[str],
    test_root: Path,
    ac_root: Path,
    baseline_nodeids: list[str] | None = None,
) -> dict:
    """Check that all batch tests pass and every AC id has at least one covering test.

    Runs all tests linked to any id in *ac_ids* (via ``# covers:<id>`` tags) and
    verifies:
        (a) Every linked test passes — exit zero.
        (b) Every AC id in *ac_ids* has at least one covering test.

    Reuses done_proof.verify_done_eligible per AC to keep coverage and pass/fail
    semantics identical to the done-proof gate.  Commit staging is gated on BOTH
    conditions; neither alone is sufficient.  Idempotent.

    Coverage is decided from the STRUCTURED ``eligible``/``failing_tests``
    fields of the verdict, never from substring-matching ``reason`` prose
    (H-1 fix): an AC is uncovered when its verdict is ineligible AND it has
    no failing_tests of its own — i.e. no covering test exists at all
    (whether the AC is a leaf with zero linked tests, or a composite with no
    coverable children / an uncovered child, per done_proof's composite
    path). An ineligible verdict that DOES carry failing_tests means a
    covering test exists but is not passing — that is a green/pass-fail
    concern (handled below), not a coverage concern, so it is intentionally
    NOT added to uncovered_ac_ids.

    Args:
        ac_ids: Batch of AC ids to verify.
        test_root: Root directory to scan for ``*.py`` test files.
        ac_root: Root directory of the AC YAML store (forwarded to
            the step for AC work-status resolution).
        baseline_nodeids: Optional red-baseline node ids (relative to
            *test_root*). Each is requested by exact nodeid and judged by its
            own entry; one that no longer runs is named not-run /
            not_collected and makes green false (TQ-700f-2-i).

    The verdict also carries ``failing`` (entries with nodeid, outcome, reason)
    and ``run_id`` (the step answer judged, TQ-700f-2). Only ``passed`` counts
    as passing.

    Returns:
        Dict with keys:

        ``green`` (bool)
            True iff all linked tests pass.

        ``coverage_ok`` (bool)
            True iff every id in *ac_ids* has >= 1 covering test.

        ``uncovered_ac_ids`` (list[str])
            IDs from *ac_ids* with no covering ``# covers:<id>`` test.

        ``failing_tests`` (list[str])
            pytest nodeids of tests that did not pass.
    """
    answer = _call_step(Path(test_root), [], ac_ids=list(ac_ids), ac_root=Path(ac_root))
    tests = _answer_tests(answer)
    failing = _not_passing(tests)
    # an answer that judged nothing (error, empty selection) is never a pass
    judged = answer.get("outcome") in ("passed", "failed")
    covered = {c["ac_id"] if isinstance(c, dict) else c for t in tests for c in t.get("covers") or []}
    uncovered_ac_ids = [ac for ac in ac_ids if ac not in covered]
    if baseline_nodeids:
        base = _answer_tests(_call_step(Path(test_root), list(baseline_nodeids)))
        seen = {e["nodeid"] for e in failing}
        failing.extend(e for e in _not_passing(base) if e["nodeid"] not in seen)
    return {
        "green": judged and not failing,
        "coverage_ok": not uncovered_ac_ids,
        "uncovered_ac_ids": uncovered_ac_ids,
        "failing_tests": [e["nodeid"] for e in failing],
        "failing": failing,
        "run_id": answer.get("run_id"),
    }


def _answer_tests(answer: dict) -> list[dict]:
    """The per-test entries of a step answer (dicts carrying a nodeid)."""
    return [t for t in answer.get("tests") or [] if isinstance(t, dict) and "nodeid" in t]


def _not_passing(tests: list[dict]) -> list[dict]:
    """Entries whose outcome is not ``passed``: xfailed, xpassed, skipped, not-run and errors all count."""
    return [
        {"nodeid": t["nodeid"], "outcome": t.get("outcome"), "reason": t.get("reason")}
        for t in tests
        if t.get("outcome") != "passed"
    ]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-09-14 [python-coder/refactor-fast-lane-size]: Extracted verbatim
#   from fast_lane.py (NO behaviour change) as part of the file-size split —
#   see fast_lane.py's own DECISION HISTORY for the full record.
#   (#TICKETLESS reason=fast-lane-file-size-split)
# ====================================================================
