"""
MODULE: unit_tests/ac_store/test_acs_1800e_2.py
GOAL: Red tests for ACS-1800e-2 - a failing or unobtainable done verdict is a refusal that
    names the state, and the record is untouched.
    Fixture: frozen real record ACS-200e (LF and CRLF) in a real ``git init`` repository.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800e_support import (  # noqa: E402
    AC_ID,
    FAILING_TEST,
    SCRIPTS_AC_STORE,
    Repo,
    done_args,
    loaded_work_status,
    make_repo,
    run_cmd,
    run_with_seam,
    store_snapshot,
)
from _ac_record_support import STORE_REL, frozen, variant  # noqa: E402

ENDINGS = ("lf", "crlf")
STATES = ("failing_test", "no_linked_test", "test_tree_not_found", "proof_check_error")
PHRASE = {
    "failing_test": "fail",
    "no_linked_test": "no linked test",
    "test_tree_not_found": "test tree not found",
    "proof_check_error": "proof check error",
}
_CANNED_ERROR = [{"kind": "canned", "returncode": 3, "stdout": json.dumps({"error": "RuntimeError: injected"})}]


def _make_state(parent: Path, state: str, ending: str) -> Repo:
    if state == "failing_test":
        return make_repo(parent, ending=ending, test="fail")
    if state == "no_linked_test":
        return make_repo(parent, ending=ending, test=None)
    if state == "proof_check_error":
        return make_repo(parent, ending=ending, test="pass")
    # The store sits in a directory no git work tree holds: no .git at or above it.
    root = parent / "bare"
    record = root / "docs" / "acceptance-criteria" / STORE_REL[AC_ID]
    record.parent.mkdir(parents=True)
    record.write_bytes(variant(frozen(AC_ID), ending))
    assert not any((p / ".git").exists() for p in (root, *root.parents)), "scratch area must hold no git work tree"
    return Repo(root, root / "docs" / "acceptance-criteria", record, root / "none.py", AC_ID)


def _run_state(repo: Repo, state: str) -> dict:
    if state == "proof_check_error":
        return run_with_seam(repo.root, _CANNED_ERROR, done_args())[1]
    return run_cmd(repo.root, done_args())[1]


@pytest.mark.parametrize("ending", ENDINGS)
@pytest.mark.parametrize("state", STATES)
def test_each_unavailable_or_failing_verdict_state_is_refused_naming_the_state(tmp_path, state, ending):
    # covers: ACS-1800e-2
    # angle: reachability
    """AC-1: each state ends in refused_done_proof whose reason names the state; the record is untouched."""
    repo = _make_state(tmp_path, state, ending)
    answer = _run_state(repo, state)
    assert answer["outcome"] == "refused_done_proof", answer
    reason = answer.get("reason", "").lower()
    assert PHRASE[state] in reason, f"the reason must name the state {PHRASE[state]!r}: {answer}"
    if state == "failing_test":
        assert FAILING_TEST in answer["reason"], "the failing test must be named"
    assert loaded_work_status(repo.bytes()) == "todo"
    if state == "proof_check_error":
        _check_oracle_child_error_contract(tmp_path, repo)


def _check_oracle_child_error_contract(tmp_path: Path, repo: Repo) -> None:
    """In process: a raising oracle makes the child entry print the error object and return 3."""
    sys.path.insert(0, str(SCRIPTS_AC_STORE))
    import _ac_record_done
    import done_proof

    def raising(*_args, **_kwargs):
        message = "injected"
        raise RuntimeError(message)

    original = done_proof.verify_done_eligible
    done_proof.verify_done_eligible = raising
    try:
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = _ac_record_done.oracle_child_main(
                ["--oracle-child", "--ac-id", AC_ID, "--ac-root", str(repo.store), "--test-root", str(repo.root)])
    finally:
        done_proof.verify_done_eligible = original
    assert code == 3
    assert json.loads(out.getvalue().strip()) == {"error": "RuntimeError: injected"}


@pytest.mark.parametrize("ending", ENDINGS)
def test_record_is_byte_identical_after_each_of_the_four_refusals(tmp_path, ending):
    # covers: ACS-1800e-2
    # angle: real_artifact
    """AC-1: record bytes and store listing are identical after each of the four states."""
    for state in STATES:
        (tmp_path / state).mkdir()
        repo = _make_state(tmp_path / state, state, ending)
        before = store_snapshot(repo.store)
        answer = _run_state(repo, state)
        assert answer["outcome"] == "refused_done_proof", (state, answer)
        assert store_snapshot(repo.store) == before, f"the store changed in state {state}"


@pytest.mark.parametrize("ending", ENDINGS)
def test_passing_tagged_test_lets_the_same_request_land(tmp_path, ending):
    # covers: ACS-1800e-2
    # angle: criterion
    """AC-2: the failing request is refused; once the tagged test passes the same request lands."""
    repo = make_repo(tmp_path, ending=ending, test="fail")
    assert run_cmd(repo.root, done_args())[1]["outcome"] == "refused_done_proof"
    repo.set_test(passing=True)
    proc, answer = run_cmd(repo.root, done_args())
    assert answer["outcome"] == "landed", answer
    assert proc.returncode == 0
    assert loaded_work_status(repo.bytes()) == "done"
