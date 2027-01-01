"""DK-900b-2-iv: a refused model answer is kept in the step record, with the reason."""

from __future__ import annotations

import ast
import json
import subprocess
from types import SimpleNamespace

import pytest

from kernel.graphs import runtime
from kernel.observability import call_record
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import model_size_support as size
from tests.kernel import run_usage_support as support
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

_NO_KEYS = json.dumps({"nope": 1})
_WRONG_FILE = build.reply(build.CODER, {"src/not_assigned/other.py": build.code_text()})


def _refused(tmp_path, install_root, monkeypatch, answer):
    store = support.new_run(FileRunStore(tmp_path / "root"), support.BUILD)
    build.fake_claude(monkeypatch, answer)
    with pytest.raises(OutputRejectedError) as caught:
        support.run_live_step(tmp_path, install_root, store, "claude")
    failed = [s for s in store.read_step_runs(support.BUILD)
              if s.node_id == "implement" and s.outcome == "failed"]
    return store, caught.value, failed


@pytest.mark.parametrize(("answer", "calls"), [(_NO_KEYS, 2), (_WRONG_FILE, 2)])
def test_a_refused_answer_and_its_reason_are_kept_in_the_step_record(
        tmp_path, deployed, monkeypatch, answer, calls):  # noqa: F811
    # covers: DK-900b-2-iv
    # angle: criterion
    store, error, failed = _refused(tmp_path, deployed, monkeypatch, answer)
    assert len(failed) == calls, "such an answer is asked for once more (DK-900b-2-ix, DK-900b-2-xii)"
    for step in failed:
        assert step.output["refused_answer"] == answer
        assert step.output["refused_because"] == str(error)
    published = tmp_path / f"consumer for {build.CODER}" / "results"
    assert not published.exists() or not build.published(published)
    assert runtime.completed_step(store, support.BUILD, "implement") is None


def test_the_reason_names_the_fault_its_position_and_the_text_around_it(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iv
    # angle: criterion
    valid = build.reply(build.CODER, {build.TARGET: "value = 1\n# " + "x" * 80 + "\n"})
    answer = valid.replace("value = 1", 'value = "bad" quote', 1)
    with pytest.raises(json.JSONDecodeError) as parsed:
        json.loads(answer)
    _, error, failed = _refused(tmp_path, deployed, monkeypatch, answer)
    message = str(error)
    assert message.startswith("Claude returned invalid JSON")
    assert str(parsed.value) in message
    assert f"char {parsed.value.pos}" in message
    assert "value = " in message
    shown = ast.literal_eval(message.split(" near ", 1)[1])
    assert len(shown) == 80
    assert shown in answer[parsed.value.pos - 80:parsed.value.pos + 80]
    assert failed[0].output["refused_answer"] == answer


def _boundary(monkeypatch, run):
    """Replace only the claude process with `run`."""
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))


def _failed_sized_step(tmp_path, install_root, monkeypatch, raised, **envelope):
    """Run the step with a requested model (sonnet) against one CLI reply."""
    reply = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
             "modelUsage": {size.SONNET: {}}, "usage": dict(size.COUNTS), **envelope}
    _boundary(monkeypatch, lambda argv, **_kwargs: subprocess.CompletedProcess(
        argv, 0, json.dumps(reply), ""))
    for alias in ("OPUS", "SONNET"):
        monkeypatch.delenv(f"ANTHROPIC_DEFAULT_{alias}_MODEL", raising=False)
    store = support.new_run(FileRunStore(tmp_path / "root"), support.BUILD)
    override = size.settings_file(tmp_path, {"implement": "standard"})
    with pytest.raises(raised) as caught:
        size.live_step(tmp_path, install_root, store, "implement", override)
    steps = store.read_step_runs(support.BUILD)
    assert [step.outcome for step in steps] == ["failed"]
    return steps[0], caught.value


@pytest.mark.parametrize("envelope", [
    {"is_error": True, "result": "the model is not available"},
    {"num_turns": 5, "result": _NO_KEYS},
    {"modelUsage": {size.OPUS: {}}, "result": _NO_KEYS},
], ids=["reported-error", "unusable-result", "another-model"])
def test_an_answer_refused_by_the_call_itself_is_kept(
        tmp_path, deployed, monkeypatch, envelope):  # noqa: F811
    # covers: DK-900b-2-iv
    # angle: criterion
    step, error = _failed_sized_step(
        tmp_path, deployed, monkeypatch, ProviderUnavailableError, **envelope)
    assert step.output == {"refused_answer": envelope["result"], "refused_because": str(error)}


def test_an_answer_with_a_lone_surrogate_is_still_kept(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iv
    # angle: boundary
    answer = "not json \ud800 here"
    step, error = _failed_sized_step(
        tmp_path, deployed, monkeypatch, OutputRejectedError, result=answer)
    assert step.output == {"refused_answer": "not json \\ud800 here",
                           "refused_because": str(error)}


def test_a_reason_with_a_lone_surrogate_is_still_kept(tmp_path):
    # covers: DK-900b-2-iv
    # angle: boundary
    store = support.new_run(FileRunStore(tmp_path / "root"), support.BUILD)
    error = OutputRejectedError("bad name \ud800")
    call_record.note_failed_call(
        error, agent="python-coder", provider="claude", started=True, reported=None, answer="x")
    call_record.record_failed_call(
        call_record.CallRecord(store, support.BUILD, "implement"), error)
    step = store.read_step_runs(support.BUILD)[0]
    assert step.output["refused_because"] == "bad name \\ud800"
    assert step.served.unknown_reason == "the call failed: bad name \\ud800"


def test_a_step_that_failed_without_an_answer_keeps_no_output(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iv
    # angle: discrimination
    def run(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    _boundary(monkeypatch, run)
    store = support.new_run(FileRunStore(tmp_path / "root"), support.BUILD)
    with pytest.raises(ProviderUnavailableError):
        support.run_live_step(tmp_path, deployed, store, "claude")
    steps = store.read_step_runs(support.BUILD)
    assert [(step.outcome, step.output) for step in steps] == [("failed", None)]
