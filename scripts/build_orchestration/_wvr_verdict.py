"""
MODULE: scripts/build_orchestration/_wvr_verdict.py
GOAL: Turn the reading of one pytest run into per-(test, wrong version) result
    rows, and the rows into the runner's one JSON verdict.
BUSINESS CONTEXT: TQ-500g-1-i / -ii. A wrong version counts as caught by a test
    only when that test failed under it by an assertion (it reached the code) and
    passed on the code as written. A failure by absence is ``did_not_load``, a
    pass is ``survived``, and anything that is neither caught nor survived leaves
    the work unfinished. The verdict comes from the runs alone: no claim made by
    an agent or by the manifest is read here.
ARCHITECTURE: Pure functions over :class:`_wvr_pytest.PytestRun`; no I/O. The
    verdict shape is TQ-500g-1-i's ``delivers_to``: ``gate_passed``,
    ``applicable``, ``verified``, ``outcome``, ``reason`` (``survivor`` |
    ``unfinished`` | ``failing on the code as written`` | text | null),
    ``results``, ``survivors``, ``unfinished`` plus the additive ``non_blocking_survivors`` (TQ-500g-2-ii, always present, ``[]`` when none:
    survivors among rows with ``blocking`` false, i.e. the to-run-later extras). A survivor outranks unfinished
    in ``reason`` because it is the definitive stop.
"""

from __future__ import annotations

import hashlib

from _wvp_store import alteration_id
from _wvr_pytest import PytestRun
from _wvr_scope import ScopedTest

DID_NOT_LOAD = "wrong version did not load: not a valid run"
NOT_APPLIED = "wrong version not applied: it changes nothing"
NOT_PREPARED = "wrong version could not be prepared"
CUT_SHORT = "was cut short"  # in the detail of a row whose run did not finish
NON_BLOCKING = frozenset({"caught", "not_in_scope", "not_applicable"})
NOT_EXECUTED = "not executed: the test runs none of the changed lines"
UNTRACED_NOTE = "run-or-not-run could not be traced for"
UNFINISHED = frozenset({"did_not_load", "not_applied", "invalid", "not_run", "not_executed"})
NO_SOURCE_OUTCOME = "wrong-version runs not applicable: no source requirement"


def row(test: str, wrong_version: str, result: str, detail: str) -> dict:
    """Build one result row; ``blocking`` follows from the result word."""
    return {
        "test": test,
        "wrong_version": wrong_version,
        "result": result,
        "blocking": result not in NON_BLOCKING,
        "detail": detail,
        **NO_IDENTITY,
    }


NO_IDENTITY = {"alteration_id": None, "source": None, "replacements": None}
UNDONE_SOURCE = "fix undone"


def identity(entry: dict | None, undone: dict[str, bytes] | None = None) -> dict:
    """The three identity keys a wrong version's rows carry (TQ-500g-1-xv).

    Args:
        entry: The wrong version's manifest entry, or ``None`` (the runner only copies, never derives).
        undone: For "the fix undone", the base content it puts back per file, else ``None``.

    Returns:
        ``{alteration_id, source, replacements}``; all null when there is nothing to name.
    """
    if undone is not None:
        shown = [{"path": rel, "old": "", "new": hashlib.sha256(undone[rel]).hexdigest()} for rel in sorted(undone)]
        return {"alteration_id": alteration_id(shown), "source": UNDONE_SOURCE, "replacements": None}
    if entry is None:
        return dict(NO_IDENTITY)
    keys = {key: entry.get(key) for key in NO_IDENTITY}
    return {**keys, "declared_by": entry["declared_by"]} if entry.get("declared_by") else keys  # TQ-500g-1-xvii: additive


def label_rows(rows: list[dict], wrong_version: str, ident: dict) -> list[dict]:
    """Return *rows* with the identity keys set on every row of *wrong_version*."""
    return [{**r, **ident} if r["wrong_version"] == wrong_version else r for r in rows]


def decided(rows: list[dict], late: dict | None) -> list[dict]:
    """The rows of one wrong version that stand: all of them, or its catches when the time limit came (*late*).

    A catch was made by a finished run; the other results may still depend on the run that was cut.
    """
    return [r for r in rows if r["result"] == "caught"] if late else rows


def timed_out_verdict(rows: list[dict], cut: dict) -> dict:
    """The verdict of a drive the gate's overall time limit ended (TQ-500g-1-xxiv).

    Args:
        rows: The rows already decided.
        cut: The ``timed_out`` facts of the place where the limit was reached.

    Returns:
        A stopped verdict: the decided rows, one ``not_run`` row for the cut place and a ``timed_out`` key.
    """
    reason = f"timed out: the gate's overall time limit was reached in the step '{cut['step']}'"
    here = row("", cut["wrong_version"] or "", "not_run", reason)
    verdict = assemble([*rows, here], reason_override=reason, outcome=reason)
    return {**verdict, "timed_out": {**cut, "rows": rows}}


def read_one(test: ScopedTest, run: PytestRun, wrong_version: str) -> tuple[str, str]:
    """Read one test's result under one wrong version from the run.

    Args:
        test: The in-scope test (its node is resolved).
        run: A finished (``ran``) reading of the run.
        wrong_version: The wrong version's display name.

    Returns:
        ``(result, detail)``.
    """
    identity = test.node.identity
    outcome = run.outcome.get(identity)
    if outcome is None:
        if identity.split("::")[0] in run.collection_failed:
            return "did_not_load", f"{DID_NOT_LOAD} (the test file failed to collect)"
        return "not_run", "the test produced no result in this run"
    if outcome == "PASSED":
        return "survived", f"passed under '{wrong_version}': the test did not notice it"
    if outcome != "FAILED":
        return "not_run", f"the test ended {outcome}, neither passed nor failed"
    kind = run.kind.get(identity)
    if kind == "assertion":
        return "caught", f"failed under '{wrong_version}' by an assertion, after reaching the code"
    if kind == "absence":
        return "did_not_load", f"{DID_NOT_LOAD} (the failure was an import, name or attribute lookup)"
    return "invalid", "the kind of the failure could not be determined from the run"


def classify_run(
    ran: list[ScopedTest], holders: list[ScopedTest], run: PytestRun, wrong_version: str, group: bool
) -> list[dict]:
    """Build the rows of one wrong-version run.

    Args:
        ran: Every test that was run.
        holders: The tests whose own entry names the wrong version.
        run: The reading of the run.
        wrong_version: The wrong version's display name.
        group: True for "the fix undone", which also stops the work when no
            test in scope fails under it.

    Returns:
        The result rows. A cut-short run gives ``not_run`` for every test.
    """
    if run.status != "ran":
        detail = f"the run was cut short ({run.status}): {run.detail}"
        return [row(t.label, wrong_version, "not_run", detail) for t in ran]
    rows: list[dict] = []
    results: list[str] = []
    for test in ran:
        result, detail = read_one(test, run, wrong_version)
        results.append(result)
        if test in holders or result != "survived":
            rows.append(row(test.label, wrong_version, result, detail))
    if group and results and all(r == "survived" for r in results):
        rows.append(row("", wrong_version, "survived", f"no test in scope failed under '{wrong_version}'"))
    return rows


def _unfinished(rows: list[dict]) -> list[dict]:
    """One entry per wrong version that has an unfinished result, and one per test it could not reach.

    A ``not_executed`` row is about one test, so its entry also names the test (TQ-500g-1-xiv).
    """
    seen: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (r["wrong_version"], r["test"] if r["result"] == "not_executed" else "")
        if r["result"] in UNFINISHED and key not in seen:
            word = "could_not_prepare" if r["detail"].startswith(NOT_PREPARED) else r["result"]
            seen[key] = {"wrong_version": r["wrong_version"], "result": word, "detail": r["detail"]}
            if word == "not_executed":
                seen[key]["test"] = r["test"]
    return list(seen.values())


def assemble(rows: list[dict], *, reason_override: str | None = None, applicable: bool = True,
             outcome: str | None = None) -> dict:
    """Compose the verdict from *rows*.

    Args:
        rows: Every result row.
        reason_override: A fixed stop reason (baseline failure, failed put-back,
            internal error); the rows are still reported.
        applicable: False when no wrong-version runs were owed.
        outcome: A fixed outcome text; derived from the rows when omitted.

    Returns:
        The verdict dict in TQ-500g-1-i's shape.
    """
    rows = [{**NO_IDENTITY, **r} for r in rows]  # every row carries the three identity keys
    blocking = [r for r in rows if r["blocking"]]  # a to-run-later extra (blocking false) never decides the gate
    survivors = [{"test": r["test"], "wrong_version": r["wrong_version"]} for r in blocking if r["result"] == "survived"]
    side = [{"test": r["test"], "wrong_version": r["wrong_version"]} for r in rows if not r["blocking"] and r["result"] == "survived"]
    unfinished = [] if reason_override else _unfinished(blocking)
    reason = reason_override or ("survivor" if survivors else "unfinished" if unfinished else None)
    gate_passed = reason is None
    if outcome is None:
        outcome = (
            "wrong-version runs passed: every wrong version was caught" if gate_passed
            else f"wrong-version runs stopped the work: {reason}"
        )
    return {
        "gate_passed": gate_passed, "applicable": applicable, "verified": bool(rows) and not unfinished and not reason_override,
        "outcome": outcome, "reason": reason, "results": rows, "survivors": survivors, "unfinished": unfinished,
        "non_blocking_survivors": side,
    }


# ================================================================================
# DECISION HISTORY
# ================================================================================
# - 2026-10-25 22:30 [python-coder]: Every row carries alteration_id, source and replacements, copied from the manifest entry (fix undone: hashed base content). (#EPIC-OnceANamedWrongVersionIsPreparedAnd/06)
# - 2026-10-25 20:30 [python-coder]: not_executed is an unfinished result; its unfinished entry names the test.
#   (#EPIC-OnceANamedWrongVersionIsPreparedAnd/04)
# - 2026-10-30 12:00 [python-coder]: A declared wrong version's rows also carry declared_by [{ac_id, entry}], copied from its manifest entry; undeclared rows do not have the key. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/08) (ADR-082)
# - 2026-12-25 23:44 [python-coder]: A drive ended by the overall limit has its own verdict. (#fast-lane/TQ-500g-1-xxiv)
