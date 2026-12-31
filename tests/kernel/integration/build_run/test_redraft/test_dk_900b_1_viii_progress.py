"""DK-900b-1-viii: new code that makes some failing tests pass and leaves the rest failing as before."""

# criterion: DK-900b-1-viii
from __future__ import annotations

import pytest

from kernel.graphs.build_run import gate_steps
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_iii_comparison import (  # noqa: F401
    SOLD,
    STOCKED,
    _errors,
    _green,
    _red,
    drafted,
)
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    CODE,
    GOOD,
    _roles,
    _run,
)

pytestmark = pytest.mark.shared_layout_reader

WRONG = GOOD.replace('assert badge(3) == "in-stock"', 'assert badge(3) == "in-the-shop"')
assert WRONG != GOOD
GONE = CODE.replace('"out-of-stock"', '"gone"')
OTHER = "unit_tests/test_x.py::test_other"


def test_tests_go_back_when_some_pass_and_the_rest_fails_as_before(install, tmp_path_factory):
    # covers: DK-900b-1-viii
    # angle: reachability
    """The second code makes the first test pass; the second test still fails as before."""
    project, outcome = _run(
        "viii-progress", install, tmp_path_factory, [WRONG, GOOD],
        [{_answers.SOURCE_PATH: GONE}, {_answers.SOURCE_PATH: CODE}])

    assert outcome.status == "waiting_host", project.record().failure
    assert _roles(project) == ["test-writer", "python-coder", "python-coder", "test-writer",
                               "pr-reviewer", "test-breaker"]
    goal = project.calls[3]["goal"]
    assert "assert 'in-stock' == 'in-the-shop'" in goal
    assert "'gone'" not in goal


def test_the_coder_drafts_first_while_it_has_its_own_redraft(drafted):  # noqa: F811
    # covers: DK-900b-1-viii
    # angle: discrimination
    state = dict(drafted)
    assert gate_steps._give_back(state, _green(STOCKED), True) is False
    assert gate_steps._give_back(state, _green(STOCKED), False) is True


def test_a_new_or_other_failure_gives_nothing_back(drafted):  # noqa: F811
    # covers: DK-900b-1-viii
    # angle: discrimination
    state = dict(drafted)
    assert gate_steps._give_back(state, _green(STOCKED), False) is True

    assert gate_steps._give_back(state, _green(STOCKED, OTHER), False) is False
    assert gate_steps._give_back(state, _green(OTHER), False) is False

    changed = _green(STOCKED)
    changed["errors"] = [{**error, "signature": "another"} for error in changed["errors"]]
    assert gate_steps._give_back(state, changed, False) is False

    empty = _green(STOCKED)
    empty["errors"] = []
    assert gate_steps._give_back(state, empty, False) is False


def test_such_a_return_is_one_of_the_three(drafted):  # noqa: F811
    # covers: DK-900b-1-viii
    # angle: boundary
    answer = _green(STOCKED)
    assert gate_steps._give_back({**drafted, "test_returns": 2}, answer, False) is True
    assert gate_steps._give_back({**drafted, "test_returns": 3}, answer, False) is False


def test_without_new_code_nothing_goes_back(drafted):  # noqa: F811
    # covers: DK-900b-1-viii
    # angle: boundary
    answer = _green(STOCKED)
    again = {**drafted, "green_runs": 1, "gate_stage": "green_gate",
             "code_gate_answer": _green(SOLD, STOCKED)}
    assert gate_steps._give_back({**again, "checked_attempt": 1}, answer, False) is False
    assert gate_steps._give_back({**again, "checked_attempt": 0}, answer, False) is True

    path = sup.Path(drafted["workspace"]) / _answers.SOURCE_PATH
    earlier = path.read_text(encoding="utf-8")
    try:
        sup._put(path, "# only a comment\n" + _answers.BEFORE)
        assert gate_steps._give_back(dict(drafted), answer, False) is False
    finally:
        sup._put(path, earlier)
