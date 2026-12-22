"""
MODULE: scripts/ac_store/_rt_compare.py
GOAL: Compare a base run answer with a current run answer of the test-run step and sort
    every currently reported test into exactly one category (TQ-700b-1, TQ-700b-1-i,
    TQ-700b-1-ii).
BUSINESS CONTEXT: A new breakage must be told apart from one that was already there. A
    test the base could not run (collection error) never excuses its failure now, a test
    missing at the base is marked absent without discarding the rest of the baseline, and
    a comparison of runs that judged nothing is refused instead of misleading.
ARCHITECTURE: ``compare_runs(base, current)`` is pure: it reads only the two answers' own
    facts, per-test entries and outcomes, embeds both answers unchanged and returns
    ``{comparable, outcome, reason, differing, base, current, tests}``. Runs made differently
    (interpreter path or version, strict, requested selection as a set, layout refused or a
    prepared copy on one side only; TQ-700b-2, TQ-700b-2-i) are refused first as
    runs_not_comparable naming every differing fact. Refusals
    (run_incomplete, run_not_judgeable) are decided before any test is sorted and carry no
    sorted entries. The sorting is table driven (``_BASE_STATE``, ``_CURRENT_STATE``,
    ``_CATEGORY``); when unsure whether a failure pre-existed the result is newly_failing.
    TQ-100 alone decides which categories block. Registered in AC_STORE_DEPLOY_MAP
    (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from _rt_outcomes import normalise_nodeid  # noqa: E402

# A base outcome read as a state: passing, failing, none (no base result) or skip (not compared).
_BASE_STATE = {
    "passed": "passing", "xpassed": "passing", "failed": "failing", "known_failing": "failing",
    "error": "none", "xfailed": "skip", "skipped": "skip",
}
_CURRENT_STATE = {
    "passed": "passing", "xpassed": "passing", "failed": "failing", "known_failing": "failing",
    "error": "failing", "not-run": "failing", "xfailed": "skip", "skipped": "skip",
}
_CATEGORY = {
    ("passing", "passing"): "unchanged_passing",
    ("passing", "failing"): "newly_failing",
    ("failing", "failing"): "already_failing",
    ("failing", "passing"): "fixed",
    ("none", "failing"): "newly_failing",
    ("none", "passing"): "fixed",
}
# Error reasons that name a test-level problem: other tests still reached results.
_TEST_LEVEL_REASONS = frozenset({
    "collection_error", "test_error", "worker_crashed", "requested_test_not_collected",
    "not_collected",
})


def _base_view(entry: dict | None, file_entry: dict | None) -> tuple[str, str | None]:
    """``(state, base_outcome)`` of one test at the base: absent when the base never had it."""
    if entry is not None:
        if entry["outcome"] == "not-run":
            return ("absent", None) if entry.get("reason") == "not_collected" else ("none", None)
        return _BASE_STATE[entry["outcome"]], entry["outcome"]
    if file_entry is not None and file_entry.get("reason") == "collection_error":
        return "none", "error"  # the file could not be collected: the base checked nothing
    return "absent", None


def _sort_one(base_state: str, current_state: str) -> str:
    """The category for one test from its base and current states."""
    if base_state == "absent":
        return "absent_at_base"
    if "skip" in (base_state, current_state):
        return "not_compared"
    return _CATEGORY[(base_state, current_state)]


def _roots(run: dict) -> list[str | None]:
    """The directories a run's own ids may be spelt against."""
    return [run.get("rootdir"), run.get("code_root")]


def _sort_tests(base: dict, current: dict) -> list[dict]:
    """One sorted entry per test the current run reports, matched by rootdir-relative id."""
    base_roots, cur_roots = _roots(base), _roots(current)
    index = {normalise_nodeid(e["nodeid"], base_roots): e for e in base["tests"]}
    out = []
    for item in current["tests"]:
        nodeid = normalise_nodeid(item["nodeid"], cur_roots)
        file = normalise_nodeid(item.get("file") or nodeid.split("::")[0], cur_roots)
        state, base_outcome = _base_view(index.get(nodeid), index.get(file))
        category = _sort_one(state, _CURRENT_STATE[item["outcome"]])
        out.append({"nodeid": nodeid, "file": file, "category": category,
                    "base_outcome": base_outcome, "current_outcome": item["outcome"]})
    return out


def _refused(base: dict, current: dict, reason: str, cause: str) -> dict:
    """A refused comparison: not comparable, outcome error, no sorted test."""
    return {"comparable": False, "outcome": "error", "reason": reason, "cause": cause,
            "differing": [{"fact": "outcome_reason",
                           "base": [base.get("outcome"), base.get("reason")],
                           "current": [current.get("outcome"), current.get("reason")]}],
            "base": base, "current": current, "tests": []}


def _refusal(base: dict, current: dict) -> dict | None:
    """The refusal for these two runs, or None when they can be compared test by test."""
    for side, run in (("base", base), ("current", current)):
        if run.get("outcome") == "incomplete":
            return _refused(base, current, "run_incomplete",
                            f"the {side} run was cut short ({run.get('reason')}); nothing was sorted")
    for side, run in (("base", base), ("current", current)):
        if run.get("outcome") == "error" and run.get("reason") not in _TEST_LEVEL_REASONS:
            return _refused(base, current, "run_not_judgeable",
                            f"the {side} run ended error with run-level reason {run.get('reason')}: "
                            "no test reached a result")
    return None


def _requested(run: dict) -> set[str]:
    """The ids a run was asked for, as a set of normalised node ids (order never matters)."""
    ids = (run.get("scope") or {}).get("requested") or []
    return {i[2:] if i.startswith("./") else i for i in ids}


def _layout_state(run: dict) -> dict:
    """The layout facts that matter: its verdict and whether a prepared copy was imported."""
    return {"layout": run.get("layout"), "prepared_copy": run.get("prepared_copy")}


def _layout_differs(base: dict, current: dict) -> bool:
    """True when either layout was refused or only one side imported a prepared copy."""
    if "refused" in (base.get("layout"), current.get("layout")):
        return True
    return bool(base.get("prepared_copy")) != bool(current.get("prepared_copy"))


def _differing_facts(base: dict, current: dict) -> list[dict]:
    """Every run fact that differs between the two runs, each with both sides' values.

    Judged on interpreter path and version, strict, the requested selection as a set and the
    layout state; never on interpreter_source and never on fresh versus rebuilt.
    """
    out = []
    pair = (base.get("interpreter") or {}, current.get("interpreter") or {})
    if any(pair[0].get(k) != pair[1].get(k) for k in ("path", "version")):
        out.append({"fact": "interpreter", "base": pair[0], "current": pair[1]})
    if base.get("strict") != current.get("strict"):
        out.append({"fact": "strict", "base": base.get("strict"), "current": current.get("strict")})
    wanted = (_requested(base), _requested(current))
    if wanted[0] != wanted[1]:
        out.append({"fact": "selection", "base": sorted(wanted[0] - wanted[1]),
                    "current": sorted(wanted[1] - wanted[0])})
    if _layout_differs(base, current):
        out.append({"fact": "layout", "base": _layout_state(base), "current": _layout_state(current)})
    return out


def _not_comparable(base: dict, current: dict, differing: list[dict]) -> dict:
    """The refusal naming every differing run fact: not comparable, no sorted test."""
    names = ", ".join(d["fact"] for d in differing)
    return {"comparable": False, "outcome": "error", "reason": "runs_not_comparable",
            "cause": f"the two runs were not made the same way; they differ in: {names}",
            "differing": differing, "base": base, "current": current, "tests": []}


def compare_runs(base: dict, current: dict) -> dict:
    """Compare two run answers and return the comparison answer (both embedded unchanged)."""
    refused = _refusal(base, current)
    if refused is not None:
        return refused
    differing = _differing_facts(base, current)
    if differing:
        return _not_comparable(base, current, differing)
    tests = _sort_tests(base, current)
    outcome = "failed" if any(t["category"] == "newly_failing" for t in tests) else "passed"
    return {"comparable": True, "outcome": outcome, "reason": None, "differing": [],
            "base": base, "current": current, "tests": tests}
