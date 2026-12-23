"""
MODULE: unit_tests/ac_store/test_acs_1800c_2.py
GOAL: Red tests for ACS-1800c-2 - every outcome of the AC-record writer is exactly one strict
    JSON document on standard output (schema ac_record.answer.v1), naming an outcome of one
    closed set, with an exit status that agrees, diagnostics on standard error only.
BUSINESS CONTEXT: The fourteen requests are run through the real command by the shared
    ``run_case`` helper of _ac_record_1800c_support (frozen real ACS-200e / BO-202 records, LF
    and CRLF, temporary git repository with nothing tagged for ACS-200e, the test-owned seam
    runner for the injected cases).  Every run is made once per module and shared by the tests.
Names the tests rely on (the contract the coder must provide):
  scripts/ac_store/_ac_record_answer.py  with the closed set as one importable constant,
  named OUTCOMES (OUTCOME_SET or CLOSED_OUTCOMES are also accepted), and every answer
  carrying the ac_record.answer.v1 keys.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

from _ac_record_1800c_support import (  # noqa: E402
    CASES, EXPECTED, NAMES, SUCCESS, expected_exit, run_case, strict_json,
)
from _ac_record_support import load  # noqa: E402

SCHEMA = "ac_record.answer.v1"
KEYS = ("schema", "outcome", "operation", "id", "field", "store_root", "record_path", "value_before",
        "value_after", "reason", "differing_fields", "allowed_values", "verdict", "parent", "stage")
CLOSED_SET = {
    "landed", "already_set", "refused_input_not_accepted", "refused_unknown_id", "refused_duplicate_id",
    "refused_unknown_field", "refused_duplicate_key", "refused_unreadable_record", "refused_value_not_allowed",
    "refused_not_a_list", "refused_value_not_storable", "refused_candidate_check", "refused_changed_after_read",
    "refused_busy", "refused_no_authority", "refused_done_proof", "failed_write",
    "not_landed_read_back_mismatch", "internal_error",
}
REQUESTED = {  # (id, field) of the command each case makes (the busy answer is the second invocation's)
    "unknown_id": ("ACS-9999z", "work_status"), "unknown_field": ("ACS-200e", "work_stauts"),
    "duplicate_key": ("BO-202", "work_status"), "no_authority": ("ACS-200e", "criteria"),
    "busy": ("ACS-200e", "readiness"),
}
GRID = [(case, name) for case in CASES for name in NAMES]


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Every (case, line-ending) request run once through the real command."""
    base = tmp_path_factory.mktemp("acs_1800c_2")
    return {(case, name): run_case(base, case, name) for case, name in GRID}


def _closed_set() -> frozenset:
    import _ac_record_answer as answer_module  # noqa: PLC0415 (absent until ACS-1800c-2 is built)

    for attr in ("OUTCOMES", "OUTCOME_SET", "CLOSED_OUTCOMES"):
        if hasattr(answer_module, attr):
            return frozenset(getattr(answer_module, attr))
    pytest.fail("_ac_record_answer exposes no closed set constant (OUTCOMES / OUTCOME_SET / CLOSED_OUTCOMES)")


def _assert_v1(answer: dict, case: str) -> None:
    missing = [k for k in KEYS if k not in answer]
    assert not missing, f"{case}: the answer lacks the ac_record.answer.v1 keys {missing}: {answer}"
    assert answer["schema"] == SCHEMA, answer
    assert answer["operation"] == "set_field", answer
    ac_id, field = REQUESTED.get(case, ("ACS-200e", "work_status"))
    assert (answer["id"], answer["field"]) == (ac_id, field), answer
    assert isinstance(answer["differing_fields"], list) and isinstance(answer["stage"], list), answer
    if case in ("landed", "already_set"):
        assert answer["reason"] is None, answer
    else:
        assert isinstance(answer["reason"], str) and answer["reason"], answer


@pytest.mark.parametrize(("case", "name"), GRID)
def test_every_outcome_prints_exactly_one_strict_json_document_on_stdout(runs, case, name):
    # covers: ACS-1800c-2
    # angle: reachability
    """AC-2: the real command, for each of the fourteen requests (LF and CRLF), prints one strict
    JSON document (no NaN, one line, nothing else) that is the ac_record.answer.v1 mapping.
    Red today: no answer carries the schema key, and the internal-error request ends in a traceback
    with an empty stdout."""
    proc = runs[(case, name)]["proc"]
    answer = strict_json(proc.stdout)
    _assert_v1(answer, case)
    assert answer["outcome"] == EXPECTED[case], answer


@pytest.mark.parametrize("name", NAMES)
def test_every_outcome_name_belongs_to_the_closed_set(runs, name):
    # covers: ACS-1800c-2
    # angle: criterion
    """AC-2: the closed set is one importable constant of _ac_record_answer equal to the nineteen
    names the record fixes; every observed outcome is a member and the run observes each of the
    fourteen expected names."""
    closed = _closed_set()
    assert closed == CLOSED_SET, (sorted(closed - CLOSED_SET), sorted(CLOSED_SET - closed))
    observed = {case: strict_json(runs[(case, name)]["proc"].stdout)["outcome"] for case in CASES}
    assert all(outcome in closed for outcome in observed.values()), observed
    assert observed == EXPECTED, observed
    assert {o for o in observed.values() if o not in SUCCESS} <= closed - set(SUCCESS)


@pytest.mark.parametrize(("case", "name"), GRID)
def test_exit_status_is_zero_only_for_landed_and_already_set(runs, case, name):
    # covers: ACS-1800c-2
    # angle: discrimination
    """AC-2: returncode 0 for landed / already_set; 1 internal, 2 refused, 3 busy, 4 failed_write,
    5 mismatch otherwise, and the status agrees with the outcome the document names.

    Wrong versions caught: exit zero on a refusal (every refused case is asserted non-zero and equal
    to its documented status); exit zero when the answer is internal_error (that case is asserted 1,
    with the exception type in the reason and no traceback).
    """
    proc = runs[(case, name)]["proc"]
    outcome = strict_json(proc.stdout)["outcome"]
    assert proc.returncode == expected_exit(outcome), (case, outcome, proc.returncode)
    assert (proc.returncode == 0) == (outcome in SUCCESS), (case, outcome, proc.returncode)
    if case == "internal_error":
        assert proc.returncode == 1
        reason = strict_json(proc.stdout)["reason"]
        assert "InjectedFault" in reason, reason
        assert "Traceback" not in proc.stderr, proc.stderr[-400:]


@pytest.mark.parametrize(("case", "name"), GRID)
def test_diagnostics_appear_only_on_standard_error(runs, case, name):
    # covers: ACS-1800c-2
    # angle: criterion
    """AC-2: no log line or traceback reaches stdout - it parses as the single document - and an
    unexpected error is logged on stderr (the project logger) without a traceback."""
    proc = runs[(case, name)]["proc"]
    answer = strict_json(proc.stdout)
    assert proc.stdout.count("\n") == 1 and "Traceback" not in proc.stdout, proc.stdout[:300]
    assert "Traceback" not in proc.stderr, proc.stderr[-400:]
    if case == "internal_error":
        assert answer["outcome"] == "internal_error", answer
        assert proc.stderr.strip(), "the internal error must be logged on stderr"
        assert "InjectedFault" in proc.stderr, proc.stderr[-400:]


@pytest.mark.parametrize("name", NAMES)
def test_busy_invocation_does_not_alter_the_record_the_first_invocation_left(runs, name):
    # covers: ACS-1800c-2
    # angle: real_artifact
    """AC-2: the second invocation (readiness -> reviewed, --wait-limit 1) answers refused_busy
    (exit 3) while the first holds the record paused at pause point (i); the file bytes do not move
    during the busy answer, and once the first invocation lands, the file is exactly the original
    record with only work_status changed - the busy request's readiness change never arrived."""
    seen = runs[("busy", name)]
    answer = strict_json(seen["proc"].stdout)
    _assert_v1(answer, "busy")
    assert (answer["outcome"], seen["proc"].returncode) == ("refused_busy", 3), answer
    assert seen["bytes_after_busy"] == seen["bytes_while_blocked"]
    assert seen["a_code"] == 0, seen["a_err"][-400:]
    first = strict_json(seen["a_out"])
    assert (first["outcome"], first["schema"]) == ("landed", SCHEMA), first
    original = load(seen["raw"]["ACS-200e"])
    assert load(seen["bytes_after_a"]) == {**original, "work_status": "in_progress"}
    assert seen["bytes_after_a"] != seen["bytes_after_busy"]
    assert seen["paths"]["ACS-200e"].read_bytes() == seen["bytes_after_a"]


# covers: ACS-1800c-2
def test_a_request_with_no_store_in_scope_answers_inside_the_closed_set(tmp_path):
    """Run from a directory with no docs/acceptance-criteria at or above it, the writer answers
    refused_unknown_id (exit 2) with a reason naming the missing store - an outcome inside the
    closed set, not internal_error - and writes nothing."""
    from _ac_record_1800b_support import set_args
    from _ac_record_1800c_support import seam_run

    empty = tmp_path / "no_store_here"
    empty.mkdir()
    proc = seam_run(empty, [], *set_args("ACS-200e", "work_status", "in_progress"))
    answer = strict_json(proc.stdout)
    _assert_v1(answer, "no_store")
    assert (answer["outcome"], proc.returncode) == ("refused_unknown_id", 2), answer
    assert "no docs/acceptance-criteria store" in answer["reason"], answer
    assert (answer["store_root"], answer["record_path"]) == (None, None), answer
    assert list(empty.iterdir()) == []
