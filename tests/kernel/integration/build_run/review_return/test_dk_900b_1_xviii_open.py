"""DK-900b-1-xviii: an author keeps its findings until the next review has judged its repair."""

# criterion: DK-900b-1-xviii
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages
from tests.kernel.integration.build_run.review_return import _runs as rv
from tests.kernel.integration.build_run.review_return.test_dk_900b_1_xviii_page import (
    FINDING,
    SECOND,
    _verdicts,
)
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import BROKEN

pytestmark = pytest.mark.shared_layout_reader

GONE = rv.CODE.replace('"out-of-stock"', '"gone"')
UNCLEAN = "import os\n" + rv.CODE


@pytest.mark.parametrize("text, answered", [(GONE, "'gone' == 'out-of-stock'"), (UNCLEAN, "F401")],
                         ids=["failing test", "lint"])
def test_a_repair_that_fails_the_green_check_keeps_the_code_findings(
        install, tmp_path, text, answered):
    # covers: DK-900b-1-xviii
    # angle: seam
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_CODE, rv.NO_FILE), rv.CLEAN],
                  codes=[rv.code("code 1"), rv.code("code 2", text), rv.code("code 3")])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == ["test-writer", "python-coder", "pr-reviewer", "python-coder",
                          "python-coder", "pr-reviewer", "test-breaker"]
    told = seen.told("python-coder")[2]
    assert rv.ON_CODE in told and rv.NO_FILE in told, "the findings no review has judged since"
    assert answered in told, "the green check's own answer"
    assert "+# code 2" in told and "+# code 1" not in told, "its latest draft"


def test_a_retry_at_the_review_question_that_fails_the_check_keeps_the_findings(
        install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xviii
    # angle: seam
    """The same files pass the check at first and fail it when a person has them checked again."""
    from kernel.graphs.build_run import gate_steps

    seen = rv.run(install, tmp_path, [
        *[rv.high(f"{rv.ON_CODE} no. {n}") for n in (1, 2, 3)], rv.CLEAN])
    assert seen.outcome.gate.gate_id == rv.GATE
    real, failed = gate_steps._gate, []

    def once(env, state, node, command):
        answer = real(env, state, node, command)
        if failed:
            return answer
        failed.append(node)
        return {**answer, "green": False, "failing_tests": ["unit_tests/test_x.py::test_flaky"]}

    monkeypatch.setattr(gate_steps, "_gate", once)
    rv.answer(seen, "retry")

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    told = seen.told("python-coder")[3]
    assert f"{rv.ON_CODE} no. 3" in told and "test_flaky" in told and "+# code 3" in told
    assert "no. 2" not in told, "a finding of an earlier verdict"


def test_new_tests_that_are_not_red_keep_the_test_findings(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: seam
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS, rv.ON_CODE), rv.CLEAN], tests=[
        rv.tests("tests 1"), _answers.test_file("green"), rv.tests("tests 3")])
    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", "gate_red_gate")

    rv.answer(seen, "redraft")

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    told = seen.told("test-writer")[2]
    assert rv.ON_TESTS in told and "## red_gate_answer" in told
    assert rv.ON_CODE not in told
    assert seen.roles.count("python-coder") == 2
    assert rv.ON_CODE in seen.told("python-coder")[1]


def test_tests_given_back_by_the_green_check_keep_the_test_findings(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: seam
    """New tests no code can pass: the coder's repair and its redraft fail alike, so they go back."""
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS, rv.ON_CODE), rv.CLEAN],
                  tests=[rv.tests("tests 1"), BROKEN, rv.tests("tests 3")])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == ["test-writer", "python-coder", "pr-reviewer",
                          "test-writer", "python-coder", "python-coder",
                          "test-writer", "pr-reviewer", "test-breaker"]
    told = seen.told("test-writer")[2]
    assert rv.ON_TESTS in told and "failing_tests" in told and rv.ON_CODE not in told
    redraft = seen.told("python-coder")[2]
    assert rv.ON_CODE in redraft and "+# code 2" in redraft and rv.ON_TESTS not in redraft
    assert "# code 3" in seen.diffs[1], "the kept draft already answers the code findings"


def test_a_judged_finding_is_in_no_later_request(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: discrimination
    """After the clean verdict the wrong-version check sends the tests back, then a person the code."""
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS, rv.ON_CODE), rv.CLEAN], unnoticed=99)
    assert seen.outcome.gate.gate_id == "gate_wrong_version_check", seen.project.record().failure
    rv.answer(seen, "redraft")

    writers, coders = seen.told("test-writer"), seen.told("python-coder")
    assert (len(writers), len(coders)) == (1 + 1 + 3, 1 + 1 + 1)
    assert [rv.ON_TESTS in goal for goal in writers] == [False, True, False, False, False]
    assert [rv.ON_CODE in goal for goal in coders] == [False, True, False]
    assert "previous_code" not in coders[2]


def test_a_page_that_fails_its_check_keeps_the_findings(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xviii
    # angle: seam
    project = pages.make_page_project(install, tmp_path)
    pages.answer_with(project, monkeypatch, {pages.PAGE: pages.GOOD},
                      {pages.PAGE: pages.HEADINGS}, {pages.PAGE: SECOND})
    reviews = _verdicts(monkeypatch, rv.high(FINDING), rv.CLEAN)

    assert sup.start(project).status == "waiting_host", pages.failure(project)

    told = [call["goal"] for call in project.calls if call["role"] == "how-to-author"]
    assert (len(told), len(reviews)) == (3, 2)
    assert FINDING in told[2] and '"reasons"' in told[2]
    assert "+# How to <Verb Phrase>" in told[2]
