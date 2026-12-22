"""TQ-700g-1-ii: when the step cannot do its job it still answers with one object that says why.

Three provoked failures, each through the DEPLOYED step as a subprocess: an unknown option, an AC
store that cannot be read, and an internal fault injected before any test session starts (a
``sitecustomize`` that makes every subprocess launch inside the step raise).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

CASES = ("request_invalid", "ac_store_unreadable", "step_internal_error")


def _provoke(layout: Path, case: str, tmp_path: Path):
    if case == "request_invalid":
        return S.run_step(layout, ["--frobnicate"])
    if case == "ac_store_unreadable":
        root = S.make_project(tmp_path / "proj", {"test_ok.py": S.PASSING})
        return S.run_step(layout, [
            "--test-root", str(root), "--ac-root", str(tmp_path / "no-such-store"),
            "--ac-ids", "ZZ-1-1"])
    root = S.make_project(tmp_path / "proj", {"test_ok.py": S.PASSING})
    return S.run_step(
        layout, S.path_request(root, "tests/test_ok.py"), env_extra=S.internal_fault_env(tmp_path))


@pytest.mark.shared_layout_reader
def test_request_invalid_ac_store_unreadable_and_step_internal_error_each_give_one_object(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: failure
    for case in CASES:
        answer = S.one_object(_provoke(shared_reference_layout, case, tmp_path / case))
        assert answer["outcome"] == "error", (case, answer)
        assert answer["reason"] == case, (case, answer)


@pytest.mark.shared_layout_reader
def test_each_object_names_its_cause_in_plain_words_with_exit_code_null(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: failure
    for case in CASES:
        answer = S.one_object(_provoke(shared_reference_layout, case, tmp_path / case))
        assert answer["exit_code"] is None, (case, answer)
        # contract pinned here: the plain-words cause sits in the answer's "cause" field
        cause = answer.get("cause")
        assert isinstance(cause, str) and len(cause.split()) >= 3, (case, answer)
    invalid = S.one_object(_provoke(shared_reference_layout, "request_invalid", tmp_path / "x"))
    assert "frobnicate" in invalid["cause"]


@pytest.mark.shared_layout_reader
def test_step_failures_never_use_usage_error_or_internal_error(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: boundary
    for case in CASES:
        answer = S.one_object(_provoke(shared_reference_layout, case, tmp_path / case))
        assert answer["reason"] not in {"usage_error", "internal_error"}, (case, answer)
        assert answer["reason"] == case, (case, answer)


@pytest.mark.shared_layout_reader
def test_standard_output_is_never_empty_and_never_only_a_traceback(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: discrimination
    """Caught: an internal fault escaping as a traceback; the step printing nothing on a fault."""
    proc = _provoke(shared_reference_layout, "step_internal_error", tmp_path)
    assert proc.stdout.strip(), f"stdout empty; stderr:\n{proc.stderr}"
    assert "Traceback (most recent call last)" not in proc.stdout
    answer = S.one_object(proc)
    assert answer["outcome"] == "error" and answer["reason"] == "step_internal_error", answer
    assert "injected internal fault" in proc.stderr, proc.stderr


@pytest.mark.shared_layout_reader
def test_process_exit_status_for_each_step_failure_is_the_one_for_error(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: criterion
    for case in CASES:
        proc = _provoke(shared_reference_layout, case, tmp_path / case)
        S.one_object(proc)
        assert proc.returncode == S.EXIT_STATUS["error"], (case, proc.returncode)


@pytest.mark.shared_layout_reader
def test_step_cli_answers_a_malformed_request_with_one_object(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1-ii
    # angle: reachability
    """Deployed copy as a subprocess with a malformed argument list."""
    proc = S.run_step(shared_reference_layout, ["--test-root"])
    answer = S.one_object(proc)
    assert answer["outcome"] == "error" and answer["reason"] == "request_invalid", answer
    assert proc.returncode == S.EXIT_STATUS["error"]
