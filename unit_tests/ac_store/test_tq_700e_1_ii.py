"""TQ-700e-1-ii: pytest's exit codes 2 to 5 are each reported for what they mean.

Each exit code is provoked for real by a throwaway project and read from the DEPLOYED test-run
step (shared reference layout) as a subprocess.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

_INTERRUPT = "def test_interrupt():\n    raise KeyboardInterrupt\n"
_BROKEN_FILE = "test_broken_collection.py"

# exit code -> (expected outcome, expected reason)
_EXPECTED = {
    2: ("incomplete", "interrupted"),
    3: ("error", "internal_error"),
    4: ("error", "usage_error"),
    5: ("error", "empty_selection"),
}


def _project_for_exit_code(tmp_path: Path, code: int) -> tuple[Path, str]:
    """Build a project whose pytest session really ends with ``code``; return (root, file)."""
    root = tmp_path / f"code{code}"
    if code == 2:
        S.make_project(root, {"test_interrupt.py": _INTERRUPT})
        return root, "tests/test_interrupt.py"
    if code == 3:
        S.make_project(root, {"test_ok.py": S.PASSING})
        (root / "conftest.py").write_text(
            "def pytest_collection_modifyitems(items):\n"
            "    raise RuntimeError('provoked internal error')\n", encoding="utf-8")
        return root, "tests/test_ok.py"
    if code == 4:
        S.make_project(root, {"test_ok.py": S.PASSING},
                       ini="[pytest]\naddopts = --no-such-option-for-tq700\n")
        return root, "tests/test_ok.py"
    S.make_project(root, {"test_none.py": S.NO_TESTS})
    return root, "tests/test_none.py"


def _run_all(layout: Path, tmp_path: Path) -> dict[int, dict]:
    answers = {}
    for code in _EXPECTED:
        root, rel = _project_for_exit_code(tmp_path, code)
        proc = S.run_step(layout, S.path_request(root, rel))
        answers[code] = S.one_object(proc)
    return answers


@pytest.mark.shared_layout_reader
def test_pytest_exit_codes_2_to_5_map_to_their_own_outcome_and_reason(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-ii
    # angle: discrimination
    """Real exit codes 2, 3, 4, 5 answer incomplete/interrupted, error/internal_error,
    error/usage_error and error/empty_selection.

    Wrong versions caught: the fix reverted; exit codes 2 to 5 flattened into one reason.
    """
    answers = _run_all(shared_reference_layout, tmp_path)
    for code, (outcome, reason) in _EXPECTED.items():
        assert answers[code]["outcome"] == outcome, (code, answers[code])
        assert answers[code]["reason"] == reason, (code, answers[code])


@pytest.mark.shared_layout_reader
def test_each_answer_exit_code_is_pytests_own_code_unchanged(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-ii
    # angle: criterion
    """Each answer's exit_code holds pytest's own code (2, 3, 4, 5), not the step's status."""
    answers = _run_all(shared_reference_layout, tmp_path)
    for code in _EXPECTED:
        assert answers[code]["exit_code"] == code, (code, answers[code])


@pytest.mark.shared_layout_reader
def test_no_two_of_the_four_answers_share_a_reason(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-ii
    # angle: boundary
    """Four runs, four distinct reasons (exactly four, none missing)."""
    answers = _run_all(shared_reference_layout, tmp_path)
    reasons = [answers[code]["reason"] for code in _EXPECTED]
    assert all(isinstance(r, str) and r for r in reasons), reasons
    assert len(set(reasons)) == 4, reasons


def _collection_error_project(tmp_path: Path) -> tuple[Path, str]:
    root = S.make_project(tmp_path / "coll", {
        _BROKEN_FILE: "def test_x(:\n    pass\n", "test_fine.py": S.PASSING})
    return root, f"tests/{_BROKEN_FILE}"


@pytest.mark.shared_layout_reader
def test_exit_code_2_from_collection_errors_is_collection_error_naming_the_file(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-ii
    # angle: discrimination
    """A suite that stops at a collection error (exit code 2) is error / collection_error
    naming the file, never incomplete / interrupted.

    Wrong versions caught: the fix reverted; the collection error condition dropped; every exit
    code 2 reported as interrupted. Control: a real interrupt (also exit code 2) stays interrupted.
    """
    layout = shared_reference_layout
    root, rel = _collection_error_project(tmp_path)
    answer = S.one_object(S.run_step(layout, S.path_request(root, rel)))
    assert answer["exit_code"] == 2, answer
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "collection_error", answer
    assert _BROKEN_FILE in str(answer), answer

    control_root, control_rel = _project_for_exit_code(tmp_path, 2)
    control = S.one_object(S.run_step(layout, S.path_request(control_root, control_rel)))
    assert control["outcome"] == "incomplete" and control["reason"] == "interrupted", control


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_4_exit_code_flattening(shared_reference_layout, tmp_path):
    # covers: TQ-700e-1-ii
    # angle: discrimination
    """Execute the step for each exit code and assert no two collapse into one outcome/reason.

    Wrong versions caught: the fix reverted; exit codes 2 to 5 flattened into one reason.
    """
    answers = _run_all(shared_reference_layout, tmp_path)
    pairs = {(a["outcome"], a["reason"]) for a in answers.values()}
    assert len(pairs) == 4, answers
    assert {a["exit_code"] for a in answers.values()} == {2, 3, 4, 5}
    assert all(a["reason"] != "run_failed" for a in answers.values()), answers
