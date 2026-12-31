"""DK-900b-2-vi: one call can hold several requests and several answers; none of them is lost."""

from __future__ import annotations

import json

import pytest

from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.build_pair.test_dk_900b_2_vi_answer_schema import (
    ANSWER, FAULT, _failed_result, _message, _process, _refused, _result, _store, _text,
    _tool_error, _tool_use,
)
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

pytestmark = pytest.mark.shared_layout_mutator

GOOD = json.dumps(ANSWER)
OTHER_GOOD = build.reply(build.CODER, {build.TARGET: build.code_text() + "# second\n"})
REMARK = "I gave the answer above."
RAW = '{"output": {"files": ["a.py"]}, "contents": {"a.py": "l1\nl2"}}'
DAMAGED = {"__unparsedToolInput": {"raw": RAW, "len": len(RAW)}}
UNREADABLE = "InputValidationError: input that could not be parsed as JSON"


def _as_text_only(**fields):
    """The CLI's last line when it reports success without a structured answer."""
    return _result(structured_output=None, **fields)


@pytest.mark.parametrize(("lines", "ending", "accepted"), [
    ([_tool_use({}), _tool_error(), _tool_use({}, 2), _tool_error(number=2),
      _tool_use(ANSWER, 3)], _result(num_turns=4, read=450_000), True),
    ([_text(GOOD), _text(GOOD, 2)], _as_text_only(read=450_000), True),
    ([_message(1, {"type": "thinking", "thinking": "hm"}), _tool_use(ANSWER)],
     _result(read=450_000), False),
    ([_text(GOOD), {"type": "assistant", "message": {
        "id": "x", "model": "<synthetic>", "content": []}}], _as_text_only(read=450_000), False),
], ids=["three-by-tool", "two-by-text", "one-in-two-blocks", "one-and-a-notice-of-the-cli"])
def test_the_token_budget_is_for_each_request_of_the_call(
        tmp_path, deployed, monkeypatch, lines, ending, accepted):  # noqa: F811
    """The step's budget is 400,000 tokens. The requests are counted, not the reported turns."""
    # covers: DK-900b-2-vi
    _process(monkeypatch, *lines, ending)

    if accepted:
        step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")
        assert step.outcome == "completed"
    else:
        step, _ = _refused(tmp_path, deployed, OutputRejectedError)
        assert "token budget" in step.output["refused_because"]


def test_the_context_of_a_step_is_its_largest_request_and_the_usage_the_sum(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use({}, 1, sent=1000), _tool_error(),
             _tool_use({}, 2, sent=1700), _tool_error(number=2), _tool_use(ANSWER, 3, sent=1500),
             _result(num_turns=4, new=0, write=0, read=4200))

    step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert (step.context_tokens, step.usage[0].input_tokens) == (1700, 4200)


def test_a_valid_text_before_a_remark_is_used(tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _text(GOOD), _text(REMARK, 2), _as_text_only(result=REMARK))

    step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert (len(calls), step.outcome) == (1, "completed")
    assert step.output["other_answers"] == [{"answer": REMARK}]


def test_of_two_different_valid_texts_before_a_remark_none_is_used(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _text(GOOD), _text(OTHER_GOOD, 2), _text(REMARK, 3),
                     _as_text_only(num_turns=3, result=REMARK))

    step, _ = _refused(tmp_path, deployed, OutputRejectedError)

    assert (len(calls), step.output["refused_answer"]) == (1, OTHER_GOOD)
    assert step.output["other_answers"] == [{"answer": GOOD}, {"answer": REMARK}]
    assert "2 different answers" in step.output["refused_because"]


def test_a_text_of_the_wrong_shape_before_a_remark_is_kept(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    wrong = json.dumps({"files": [build.TARGET]})
    _process(monkeypatch, _text(wrong), _text(REMARK, 2), _as_text_only(result=REMARK))

    # text without the outer parts is asked for once more (DK-900b-2-ix)
    step, _ = _refused(tmp_path, deployed, OutputRejectedError, calls=2)

    assert step.output["refused_answer"] == wrong
    assert step.output["other_answers"] == [{"answer": REMARK}]
    assert "exactly 'output' and 'contents'" in step.output["refused_because"]


@pytest.mark.parametrize("said", ["done", '{"output": '], ids=["remark", "damaged-text"])
@pytest.mark.parametrize(("given", "kept", "fault"), [
    (DAMAGED, RAW, UNREADABLE), ({"output": {}}, '{"output": {}}', FAULT),
], ids=["damaged", "wrong-shape"])
def test_an_answer_the_tool_refused_is_kept_when_only_text_follows(
        tmp_path, deployed, monkeypatch, said, given, kept, fault):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _tool_use(given), _tool_error(fault), _text(said, 2),
                     _as_text_only(result=said))

    step, _ = _refused(tmp_path, deployed, OutputRejectedError)

    assert len(calls) == 1, "the step is not asked once more by itself"
    assert step.output["refused_answer"] == kept
    assert step.output["other_answers"] == [{"answer": said}]
    assert "no answer of the required shape" in step.output["refused_because"]
    assert fault in step.output["refused_because"]


def test_a_valid_text_after_an_answer_the_tool_refused_is_used(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use(DAMAGED), _tool_error(UNREADABLE), _text(GOOD, 2),
             _as_text_only(result=GOOD))

    step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert step.output["other_answers"] == [{"answer": RAW, "refused_because": UNREADABLE}]


def test_a_valid_text_before_an_answer_the_tool_refused_is_not_used(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _text(GOOD), _tool_use(DAMAGED, 2), _tool_error(UNREADABLE, 2),
             _text(REMARK, 3), _as_text_only(num_turns=3, result=REMARK))

    step, _ = _refused(tmp_path, deployed, OutputRejectedError)

    assert step.output["other_answers"] == [{"answer": GOOD}, {"answer": REMARK}]


def test_a_valid_text_of_a_call_that_ran_out_of_turns_is_the_one_kept(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use(DAMAGED), _tool_error(UNREADABLE), _text(GOOD, 2),
             _failed_result("error_max_turns"), code=1)

    step, _ = _refused(tmp_path, deployed, OutputRejectedError)

    assert step.output["refused_answer"] == GOOD
    assert step.output["other_answers"] == [{"answer": RAW, "refused_because": UNREADABLE}]
    assert UNREADABLE in step.output["refused_because"]


def test_a_damaged_text_without_the_tool_is_asked_for_once_more_as_before(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _text(RAW), _text(REMARK, 2), _as_text_only(result=REMARK))
    store = _store(tmp_path)

    with pytest.raises(OutputRejectedError, match="invalid JSON"):
        sup.run_live_step(tmp_path, deployed, store, "claude")

    assert len(calls) == 2
    assert {s.output["refused_answer"] for s in store.read_step_runs(sup.BUILD)} == {RAW}


def test_earlier_answers_are_kept_whatever_the_call_came_to(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    first = [_tool_use(DAMAGED), _tool_error(UNREADABLE), _tool_use(ANSWER, 2)]
    earlier = [{"answer": RAW, "refused_because": UNREADABLE}]
    _process(monkeypatch, *first, _result(num_turns=3))
    step = sup.run_live_step(tmp_path / "good", deployed, _store(tmp_path / "good"), "claude")
    assert step.output["other_answers"] == earlier

    _process(monkeypatch, *first, _tool_error(number=2),
             _failed_result("error_max_turns"), code=1)
    step, _ = _refused(tmp_path / "bad", deployed, OutputRejectedError)
    assert (json.loads(step.output["refused_answer"]), step.output["other_answers"]) == (
        ANSWER, earlier)


def test_an_older_claude_code_is_named_with_the_option_it_does_not_know(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, code=1, stderr="error: unknown option '--json-schema'\n")

    with pytest.raises(ProviderUnavailableError) as caught:
        sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert "--json-schema" in str(caught.value)
    assert "Update Claude Code" in str(caught.value)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [test-writer]: New module, red first, after an independent review of the change.
#   (#DK-900b-2-vi)
# ====================================================================
