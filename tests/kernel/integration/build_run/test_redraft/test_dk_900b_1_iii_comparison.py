"""DK-900b-1-iii: when a failed green check counts as failing exactly as the check before."""

from __future__ import annotations

from typing import Any

import pytest

from kernel.graphs.build_run import gate_steps
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

SOLD, STOCKED = (f"unit_tests/test_x.py::{name}" for name in _answers.TEST_NAMES[:2])


def _errors(*names: str) -> list[dict]:
    return [{"nodeid": name, "signature": f"unit_tests/test_x.py:11 boom {name[-5:]}"}
            for name in names]


def _red(*names: str, **more) -> dict:
    return {"gate_passed": True, "errors": _errors(*names),
            "red": [{"nodeid": name, "outcome": "FAILED"} for name in names], **more}


def _green(*names: str) -> dict:
    return {"green": False, "failing_tests": list(names), "errors": _errors(*names)}


@pytest.fixture(scope="module")
def drafted(tmp_path_factory) -> dict:
    """The state after the coder's first draft, before any green check."""
    workspace = sup.make_workspace(tmp_path_factory.mktemp("compared"))
    sup._put(workspace / _answers.SOURCE_PATH, _answers.AFTER)
    return {"workspace": str(workspace), "test_files": [_answers.TEST_PATH], "code_attempt": 1,
            "changed_files": [_answers.SOURCE_PATH, _answers.TEST_PATH],
            "red_gate_answer": _red(SOLD, STOCKED)}


def _back(state: dict, answer: dict, **more) -> bool:
    merged: Any = {**state, **more}
    return gate_steps._tests_go_back(merged, answer)


def test_the_same_failure_goes_back_also_when_the_checks_spell_the_file_differently(drafted):
    # covers: DK-900b-1-iii
    # angle: boundary
    now = _green(STOCKED, SOLD)
    assert _back(drafted, now)

    short = {name: name.removeprefix("unit_tests/") for name in (SOLD, STOCKED)}
    now["failing_tests"] = [short[name] for name in now["failing_tests"]]
    now["errors"] = [{**error, "nodeid": short[error["nodeid"]]} for error in now["errors"]]
    assert _back(drafted, now)


def test_an_old_test_that_failed_in_the_same_way_before_goes_back_too(drafted):
    # covers: DK-900b-1-iii
    # angle: boundary
    red = {**_red(SOLD, preexisting=[{"nodeid": STOCKED, "outcome": "FAILED"}]),
           "errors": _errors(SOLD, STOCKED)}
    assert _back(drafted, _green(SOLD, STOCKED), red_gate_answer=red)


@pytest.mark.parametrize("red", [
    pytest.param({**_red(SOLD, STOCKED), "errors": _errors(SOLD)}, id="red-without-a-signature"),
    pytest.param(_red(SOLD, preexisting=[{"nodeid": STOCKED, "outcome": "FAILED"}]),
                 id="old-test-that-failed-before"),
    pytest.param(_red(SOLD, STOCKED), id="red-test-that-passes-now"),
    pytest.param(None, id="no-answer")])
def test_a_test_that_failed_before_and_passes_now_keeps_the_tests(drafted, red):
    # covers: DK-900b-1-iii
    # angle: discrimination
    assert not _back(drafted, _green(SOLD), red_gate_answer=red)


def test_a_green_check_that_passed_before_is_the_last_check(drafted):
    # covers: DK-900b-1-iii
    # angle: boundary
    """A person had the coder draft again at the wrong-version question; the draft broke the code."""
    assert not _back(drafted, _green(SOLD, STOCKED), code_attempt=2, green_runs=1,
                     checked_attempt=1, gate_stage="wrong_version_check",
                     redrafted=["wrong_version_check"], code_gate_answer={"survivors": ["x"]})


def test_a_checkpoint_of_before_this_rule_does_not_count_as_new_code(drafted):
    # covers: DK-900b-1-iii
    # angle: regression
    held = {"code_attempt": 2, "green_runs": 2, "gate_stage": "green_gate",
            "redrafted": ["green_gate"], "code_gate_answer": _green(SOLD)}

    assert not _back(drafted, _green(SOLD), **held)
    assert _back(drafted, _green(SOLD), **held, checked_attempt=1)


def test_a_new_file_counts_as_more_than_comments(drafted, tmp_path):
    # covers: DK-900b-1-iii
    # angle: boundary
    workspace = sup.make_workspace(tmp_path)
    sup._put(workspace / _answers.SOURCE_PATH, "# only a note\n" + _answers.BEFORE)
    state = {**drafted, "workspace": str(workspace)}
    assert not _back(state, _green(SOLD, STOCKED))

    sup._put(workspace / "scripts" / "y.py", "# new\n")
    assert _back(state, _green(SOLD, STOCKED),
                 changed_files=[*drafted["changed_files"], "scripts/y.py"])
