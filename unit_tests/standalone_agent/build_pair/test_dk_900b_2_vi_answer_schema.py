"""DK-900b-2-vi: Claude is given the shape of a build or planning answer as a JSON Schema."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kernel.graphs import runtime
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

ANSWER = json.loads(build.reply(build.CODER))
OUT_OF_TURNS = ("error_max_turns", "error_max_structured_output_retries")
FAULT = "Output does not match required schema: /contents: must be object"
SONNET = "claude-sonnet-5-5"


def _message(number, block, sent=None):
    """One block of the model's message `number`; `sent` is what that one request read."""
    usage = None if sent is None else {
        "input_tokens": 0, "output_tokens": 1, "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": sent}
    return {"type": "assistant", "message": {
        "id": f"msg_{number}", "model": SONNET, "content": [block], "usage": usage}}


def _tool_use(answer, number=1, sent=None):
    return _message(number, {"type": "tool_use", "id": f"t{number}", "name": "StructuredOutput",
                             "input": answer}, sent)


def _text(text, number=1, sent=None):
    return _message(number, {"type": "text", "text": text}, sent)


def _tool_error(text=FAULT, number=1):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": f"t{number}", "is_error": True, "content": text}]}}


def _result(new=5, out=40, write=300, read=20, **fields):
    """The CLI's last line for a finished call; a field given as None is left out."""
    line = {
        "type": "result", "subtype": "success", "is_error": False, "num_turns": 2,
        "permission_denials": [], "result": json.dumps(ANSWER), "structured_output": ANSWER,
        "usage": {"input_tokens": new, "output_tokens": out,
                  "cache_creation_input_tokens": write, "cache_read_input_tokens": read},
        "modelUsage": {SONNET: {"inputTokens": new, "outputTokens": out,
                                "cacheCreationInputTokens": write,
                                "cacheReadInputTokens": read}},
        **fields}
    return {name: value for name, value in line.items() if value is not None}


def _failed_result(subtype, **counts):
    return _result(subtype=subtype, is_error=True, num_turns=4, result=None,
                   structured_output=None, **counts)


def _process(monkeypatch, *lines, code=0, stderr=""):
    """Replace only the claude process; it prints `lines` as a stream after its first line."""
    calls = []
    stdout = "\n".join(json.dumps(line, ensure_ascii=False) for line in (
        {"type": "system", "subtype": "init"}, *lines))

    def run(argv, **_kwargs):
        system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text("utf-8")
        calls.append({"argv": argv, "system": system})
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    return calls


def _store(tmp_path):
    return sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)


def _refused(tmp_path, install_root, raised, calls=1):
    """Run the live coder step expecting `raised` after `calls`; return its first record and the store."""
    store = _store(tmp_path)
    with pytest.raises(raised):
        sup.run_live_step(tmp_path, install_root, store, "claude")
    steps = store.read_step_runs(sup.BUILD)
    assert [step.outcome for step in steps] == ["failed"] * calls
    return steps[0], store


def test_the_shape_is_sent_and_the_structured_answer_is_used(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _tool_use(ANSWER), _result(result="Here you go."))

    step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert (step.outcome, step.output["payload"]["files"]) == ("completed", [build.TARGET])
    argv, system = calls[0]["argv"], calls[0]["system"]
    shape = json.loads(argv[argv.index("--json-schema") + 1])
    assert "draft-07" in shape["$schema"]
    assert sorted(shape["required"]) == ["contents", "output"]
    assert "files" in shape["properties"]["output"]["required"]
    assert "$schema" not in shape["properties"]["output"]
    assert "StructuredOutput" in system
    assert "You have no tools" not in system and "Return only a JSON object" not in system


def test_a_structured_answer_passes_our_own_checks_too(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    other = "src/not_assigned/other.py"
    answer = json.loads(build.reply(build.CODER, {other: build.code_text()}))
    _process(monkeypatch, _tool_use(answer), _result(structured_output=answer, result="Done."))

    # A coder's undeclared file is asked for once more (DK-900b-2-xii): the same answer again.
    step, _ = _refused(tmp_path, deployed, OutputRejectedError, calls=2)

    assert json.loads(step.output["refused_answer"]) == answer
    assert other in step.output["refused_because"]


def test_a_line_separator_inside_a_file_text_does_not_cut_the_answer(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    text = build.code_text() + 'MARK = "\u2028\x85"\n'
    answer = json.loads(build.reply(build.CODER, {build.TARGET: text}))
    _process(monkeypatch, _tool_use(answer), _result(structured_output=answer, result=None))

    step = sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    assert step.outcome == "completed"


def test_no_other_tool_is_allowed_and_the_turns_are_limited(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(monkeypatch, _tool_use(ANSWER), _result(num_turns=4))

    sup.run_live_step(tmp_path, deployed, _store(tmp_path), "claude")

    argv = calls[0]["argv"]
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--output-format") + 1] == "stream-json" and "--verbose" in argv
    assert argv[argv.index("--max-turns") + 1] == "3"
    assert "--strict-mcp-config" in argv and "--allowedTools" not in argv


@pytest.mark.parametrize("fields", [
    {"permission_denials": [{"tool_name": "Bash"}]}, {"num_turns": 5}, {"num_turns": True},
], ids=["another-tool", "too-many-turns", "no-turn-count"])
def test_a_call_outside_its_limits_is_refused(
        tmp_path, deployed, monkeypatch, fields):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use(ANSWER), _result(**fields))

    step, _ = _refused(tmp_path, deployed, ProviderUnavailableError)

    assert "requested tools or exceeded" in step.output["refused_because"]


def _counts(store):
    record = sup.records(store, sup.BUILD)[0]
    return [record[name] for name in sup.COUNTS]


def test_every_turn_of_the_call_is_counted(tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use(ANSWER), _result(num_turns=3, new=7, out=900, write=80, read=60))
    store = _store(tmp_path)

    sup.run_live_step(tmp_path, deployed, store, "claude")

    assert _counts(store) == [7, 900, 80, 60]


@pytest.mark.parametrize("subtype", OUT_OF_TURNS)
def test_every_turn_of_a_call_without_an_answer_is_counted(
        tmp_path, deployed, monkeypatch, subtype):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _tool_use(ANSWER),
             _failed_result(subtype, new=8, out=1200, write=90, read=70), code=1)

    _, store = _refused(tmp_path, deployed, OutputRejectedError)

    assert _counts(store) == [8, 1200, 90, 70]


@pytest.mark.parametrize("subtype", OUT_OF_TURNS)
def test_no_answer_within_the_turns_is_a_refused_answer_that_stays_readable(
        tmp_path, deployed, monkeypatch, subtype):  # noqa: F811
    # covers: DK-900b-2-vi
    last = {"output": {"files": [build.TARGET]}, "contents": "größer"}
    calls = _process(monkeypatch, _tool_use({"output": {}}), _tool_error("an earlier fault"),
                     _tool_use(last, 2), _tool_error(number=2), _failed_result(subtype), code=1)

    step, store = _refused(tmp_path, deployed, OutputRejectedError)

    assert len(calls) == 1
    assert json.loads(step.output["refused_answer"]) == last
    assert "größer" in step.output["refused_answer"]
    assert "3 turns" in step.output["refused_because"]
    assert "must be object" in step.output["refused_because"]
    assert runtime.completed_step(store, sup.BUILD, "implement") is None


def test_text_of_a_call_that_ran_out_of_turns_is_kept(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    calls = _process(
        monkeypatch, _text('{"output": '), _failed_result("error_max_turns"), code=1)

    step, _ = _refused(tmp_path, deployed, OutputRejectedError)

    assert (len(calls), step.output["refused_answer"]) == (1, '{"output": ')


def test_success_without_a_structured_answer_is_read_and_checked_as_text(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-vi
    _process(monkeypatch, _result(structured_output=None))
    step = sup.run_live_step(tmp_path / "good", deployed, _store(tmp_path / "good"), "claude")
    assert step.outcome == "completed"

    _process(monkeypatch, _result(structured_output=None, result="not json"))
    step, _ = _refused(tmp_path / "bad", deployed, OutputRejectedError)
    assert step.output["refused_answer"] == "not json"
    assert "invalid JSON" in step.output["refused_because"]


def test_the_test_breaker_is_told_where_its_reply_object_goes(
        tmp_path, deployed, monkeypatch, capsys):  # noqa: F811
    # covers: DK-900b-2-vi
    workspace = rv.make_workspace(tmp_path)

    code, receipt, calls = rv.answer(
        deployed, workspace, rv.assignment(rv.BREAKER), rv.alterations(), monkeypatch, capsys)

    assert code == 0, receipt
    assert "--json-schema" in calls[0]["argv"]
    assert 'that object goes under "output"' in calls[0]["system"]
    assert "StructuredOutput" in calls[0]["system"]
    assert "You have no tools" not in calls[0]["system"]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [test-writer]: Messages carry their id and usage; what several answers of one call
#   come to is tested in test_dk_900b_2_vi_several_answers. (#DK-900b-2-vi)
# - 2026-12-28 [test-writer]: New module, red first. (#DK-900b-2-vi)
# ====================================================================
