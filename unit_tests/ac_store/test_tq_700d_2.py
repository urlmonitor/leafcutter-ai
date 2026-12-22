"""TQ-700d-2: an interpreter that cannot load the project is refused by name, never a test failure."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700d1_support as D  # noqa: E402
import _tq700d2_support as P  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_interpreter_that_cannot_import_the_project_gives_project_package_not_importable(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-2
    # angle: failure
    """A .venv interpreter without fxpkg gives outcome error / project_package_not_importable."""
    root = P.make_project_with_package(tmp_path / "ws")
    D.make_venv(root)
    answer, proc = P.refusal_answer(shared_reference_layout, root)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "project_package_not_importable", answer
    assert proc.returncode == S.EXIT_STATUS["error"]


@pytest.mark.shared_layout_reader
def test_refusal_names_the_interpreter_path_its_source_venv_and_package_fxpkg(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-2
    # angle: failure
    """The refusal carries the interpreter path, interpreter_source venv and the package name."""
    root = P.make_project_with_package(tmp_path / "ws")
    venv_python = D.make_venv(root)
    answer, _ = P.refusal_answer(shared_reference_layout, root)
    assert answer["reason"] == "project_package_not_importable", answer
    assert answer["interpreter"]["path"] == str(venv_python), answer["interpreter"]
    assert answer["interpreter_source"] == "venv", answer
    assert P.PACKAGE in P.without_tests(answer), answer


@pytest.mark.shared_layout_reader
def test_refused_run_reports_no_test_failed_and_none_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700d-2
    # angle: discrimination
    """must_catch: an import error reported as a failed test, and a refusal that swallows real
    failures. The control project imports fine and its failing test IS reported failed."""
    refused = P.make_project_with_package(tmp_path / "refused")
    D.make_venv(refused)
    answer, _ = P.refusal_answer(shared_reference_layout, refused)
    assert answer["reason"] == "project_package_not_importable", answer
    outcomes = P.reported_outcomes(answer)
    assert "failed" not in outcomes and "passed" not in outcomes, answer["tests"]
    assert answer["outcome"] != "failed", answer

    control = P.make_project_with_package(tmp_path / "control", P.FAILING_AFTER_IMPORT,
                                          importable=True)
    D.make_venv(control)
    control_answer, _ = P.refusal_answer(shared_reference_layout, control)
    assert control_answer["outcome"] == "failed", control_answer
    assert P.reported_outcomes(control_answer).count("failed") == 1, control_answer["tests"]
    assert control_answer.get("reason") != "project_package_not_importable"


@pytest.mark.shared_layout_reader
def test_interpreter_that_cannot_import_pytest_gives_test_interpreter_unusable(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-2
    # angle: failure
    """A .venv without pytest gives error / test_interpreter_unusable naming that interpreter."""
    root = P.make_project_with_package(tmp_path / "ws", importable=True)
    venv_python = P.make_venv_without_pytest(root)
    answer, proc = P.refusal_answer(shared_reference_layout, root)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "test_interpreter_unusable", answer
    assert answer["interpreter"]["path"] == str(venv_python), answer["interpreter"]
    assert answer["interpreter_source"] == "venv", answer
    assert P.reported_outcomes(answer) == [], answer["tests"]
    assert proc.returncode == S.EXIT_STATUS["error"]
