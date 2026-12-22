"""TQ-700e-2-ii: the time budget scales with the file count and an explicit budget is exact.

The default budget must be done_proof's own file-count-scaled budget, reused by import, so each
test compares the step's stated budget with ``done_proof._resolve_pytest_timeout_seconds``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import _tq700g1_support as S  # noqa: E402

_ENV_VAR = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"


def _request(root: Path, count: int, *extra: str) -> list[str]:
    S.make_project(root, {f"test_f{i}.py": S.PASSING for i in range(count)})
    rels = [f"tests/test_f{i}.py" for i in range(count)]
    return ["--test-root", str(root), "--paths", *rels, *extra]


def _budget(layout: Path, args: list[str]) -> float:
    answer = S.one_object(S.run_step(layout, args, env_extra={_ENV_VAR: ""}))
    assert answer["outcome"] == "passed", answer
    return answer["budget_seconds"]


def _done_proof_budget(count: int, monkeypatch) -> float:
    monkeypatch.delenv(_ENV_VAR, raising=False)
    from scripts.ac_store import done_proof

    return done_proof._resolve_pytest_timeout_seconds([Path(f"t{i}.py") for i in range(count)])


@pytest.mark.shared_layout_reader
def test_ten_files_get_a_strictly_larger_budget_than_one_file(
        shared_reference_layout, tmp_path, monkeypatch):
    # covers: TQ-700e-2-ii
    # angle: boundary
    """The 10-file budget is strictly larger than the 1-file budget, and both are done_proof's."""
    one = _budget(shared_reference_layout, _request(tmp_path / "one", 1))
    ten = _budget(shared_reference_layout, _request(tmp_path / "ten", 10))
    assert ten > one, (one, ten)
    assert one == _done_proof_budget(1, monkeypatch), one
    assert ten == _done_proof_budget(10, monkeypatch), ten


@pytest.mark.shared_layout_reader
def test_explicit_budget_override_of_42_seconds_is_used_exactly(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-ii
    # angle: boundary
    """An explicit 42-second budget is stated exactly for the 1-file and the 10-file request."""
    for count in (1, 10):
        args = _request(tmp_path / f"n{count}", count, "--budget-seconds", "42")
        assert _budget(shared_reference_layout, args) == 42, count
    # the explicit budget outranks done_proof's own environment override, which the default
    # budget (reused from done_proof by import) honours: 77 by environment, 42 by request
    env = {_ENV_VAR: "77"}
    default = S.one_object(S.run_step(
        shared_reference_layout, _request(tmp_path / "env", 1), env_extra=env))
    assert default["budget_seconds"] == 77, default
    both = S.one_object(S.run_step(
        shared_reference_layout, _request(tmp_path / "env2", 1, "--budget-seconds", "42"),
        env_extra=env))
    assert both["budget_seconds"] == 42, both
    # a non-positive override is refused, not used or scaled
    bad = S.one_object(S.run_step(
        shared_reference_layout, _request(tmp_path / "bad", 1, "--budget-seconds", "0")))
    assert bad["outcome"] == "error" and bad["reason"] == "request_invalid", bad


@pytest.mark.shared_layout_reader
def test_step_cli_states_the_scaled_budget_in_its_printed_answer(
        shared_reference_layout, tmp_path, monkeypatch):
    # covers: TQ-700e-2-ii
    # angle: reachability
    """The deployed run_tests.py prints budget_seconds for 1 and 10 files; they must follow
    done_proof's scaling and the 10-file one must be strictly larger."""
    printed = {}
    for count in (1, 10):
        proc = S.run_step(shared_reference_layout, _request(tmp_path / f"c{count}", count),
                          env_extra={_ENV_VAR: ""})
        assert proc.returncode == 0, proc.stderr
        printed[count] = S.one_object(proc)["budget_seconds"]
    assert printed[10] > printed[1], printed
    assert printed[1] == _done_proof_budget(1, monkeypatch), printed
    assert printed[10] == _done_proof_budget(10, monkeypatch), printed
