"""TQ-700a-2: a passing scoped run says it was scoped (KI-BO-20260831-1520).

Every test runs the DEPLOYED shared test-run step (shared reference layout, never a build.py of
its own) as a subprocess on a real workspace: two tests linked to FX-100a-1 pass, and an unrelated
test ``tests/test_other.py::test_unrelated`` that is linked to nothing fails.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a2_support as A  # noqa: E402
import _tq700a1_support as W  # noqa: E402


@pytest.mark.shared_layout_reader
def test_scoped_pass_reports_passed_with_ac_ids_scope_and_whole_suite_false(shared_reference_layout, tmp_path):
    # covers: TQ-700a-2
    # angle: criterion
    """The AC-id request answers passed, scope kind ac_ids, whole_suite false."""
    root, store = A.workspace(tmp_path)
    answer = A.scoped_answer(Path(shared_reference_layout), root, store)
    assert answer["outcome"] == "passed", answer
    assert answer["scope"]["kind"] == "ac_ids", answer["scope"]
    assert answer["whole_suite"] is False, answer
    assert sorted(answer["scope"]["nodeids"]) == sorted(A.LINKED), answer["scope"]


@pytest.mark.shared_layout_reader
def test_scoped_answer_never_mentions_the_unrelated_failing_test(shared_reference_layout, tmp_path):
    # covers: TQ-700a-2
    # angle: boundary
    """test_unrelated is in no per-test entry, no scope list and no text of the scoped answer."""
    root, store = A.workspace(tmp_path)
    answer = A.scoped_answer(Path(shared_reference_layout), root, store)
    assert answer["outcome"] == "passed", answer
    assert A.UNRELATED not in W.result_ids(answer), answer["tests"]
    assert sorted(W.result_ids(answer)) == sorted(A.LINKED), answer["tests"]
    text = json.dumps(answer)
    assert "test_unrelated" not in text, text
    assert "UNRELATED-FAILURE-MARKER" not in text, text


@pytest.mark.shared_layout_reader
def test_full_suite_request_fails_naming_unrelated_test_with_whole_suite_true(shared_reference_layout, tmp_path):
    # covers: TQ-700a-2
    # angle: criterion
    """The full-suite request on the same workspace fails, names test_unrelated failed, whole_suite true."""
    root, store = A.workspace(tmp_path)
    answer = A.full_answer(Path(shared_reference_layout), root, store)
    assert answer["outcome"] == "failed", answer
    assert answer["whole_suite"] is True, answer
    assert answer["scope"]["kind"] == "full", answer["scope"]
    failed = {t["nodeid"] for t in answer["tests"] if t["outcome"] == "failed"}
    assert failed == {A.UNRELATED}, answer["tests"]


@pytest.mark.shared_layout_reader
def test_ki_bo_20260831_1520_scoped_pass_is_not_a_whole_change_pass(shared_reference_layout, tmp_path):
    # covers: TQ-700a-2
    # angle: discrimination
    """Regression for KI-BO-20260831-1520, executing the step itself on real workspaces.

    Wrong versions caught: (1) reverting the fix, so a scoped pass is read as the whole change;
    (2) whole_suite not derived from the resolved scope kind; (3) whole_suite inferred from the
    outcome (passed -> true) or from the number of tests collected (all tests collected -> true).
    The three workspaces below separate those: a scoped pass, a scoped run that collects every
    test in the suite, a scoped failure, and a full pass.
    """
    layout = Path(shared_reference_layout)
    # Scoped pass beside an unrelated failure: scoped, never whole.
    root, store = A.workspace(tmp_path / "a")
    scoped_pass = A.scoped_answer(layout, root, store)
    assert (scoped_pass["outcome"], scoped_pass["whole_suite"]) == ("passed", False), scoped_pass
    # The unrelated test was never run, so its failure did not vanish from a whole-suite verdict.
    assert A.full_answer(layout, root, store)["outcome"] == "failed"
    # Scoped run whose selection is the entire suite: the count equals the suite, the kind is still ac_ids.
    root_all, store_all = A.workspace(tmp_path / "b", other_source=(
        "def test_unrelated():\n    # covers: " + A.AC_ID + "\n    assert True\n"))
    scoped_all = A.scoped_answer(layout, root_all, store_all)
    full_all = A.full_answer(layout, root_all, store_all)
    assert scoped_all["collected"] == full_all["collected"] == 3, (scoped_all, full_all)
    assert (scoped_all["outcome"], scoped_all["whole_suite"]) == ("passed", False), scoped_all
    assert (full_all["outcome"], full_all["whole_suite"]) == ("passed", True), full_all
    # Scoped failure: still scoped.
    root_bad, store_bad = A.workspace(tmp_path / "c", other_source=(
        "def test_unrelated():\n    # covers: " + A.AC_ID + "\n    assert False\n"))
    scoped_bad = A.scoped_answer(layout, root_bad, store_bad)
    assert (scoped_bad["outcome"], scoped_bad["whole_suite"]) == ("failed", False), scoped_bad
