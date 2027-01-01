"""DK-900b-2-v: a model answer with damaged JSON is asked for once more, with what was wrong."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kernel.contracts.base import utc_now
from kernel.contracts.capability import RequestedModel
from kernel.graphs import runtime
from kernel.graphs import model_step
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.persistence.base import CancelInfo
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.ba import claude, claude_host
from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture: the install root)

LARGE = 10_000_000


def _usage(number: int) -> dict[str, int]:
    """Four distinct counts per call number."""
    base = 10 * number
    return {"input_tokens": base + 1, "output_tokens": base + 2,
            "cache_creation_input_tokens": base + 3, "cache_read_input_tokens": base + 4}


def _damaged() -> tuple[str, str, int]:
    valid = build.reply(build.CODER)
    damaged = valid.replace("\\n", "\n", 1)
    assert damaged != valid
    with pytest.raises(json.JSONDecodeError) as raised:
        json.loads(damaged)
    return valid, damaged, raised.value.pos


def _boundary(monkeypatch, answers, during=None):
    """Replace only the process; each answer is a text or a dict merged into the envelope."""
    calls: list[dict] = []

    def run(argv, **kwargs):
        system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text("utf-8")
        calls.append({"argv": argv, "input": kwargs.get("input"), "system": system})
        assert len(calls) <= 3, "the step is asked again and again"
        if during is not None and len(calls) == 1:
            during()
        item = answers[min(len(calls) - 1, len(answers) - 1)]
        envelope = {
            "type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
            "modelUsage": {"claude-sonnet-5-6": {}}, "usage": _usage(len(calls))}
        if isinstance(item, dict):
            envelope.update(item)
        else:
            envelope["result"] = item
        return subprocess.CompletedProcess(argv, 0, json.dumps(envelope), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    return calls


def _drive(tmp_path, install_root, store, allowance=LARGE):
    workspace = build.build_workspace(tmp_path, build.CODER)
    fields = build.assignment(build.CODER)
    goal = fields.pop("goal")
    fields["limits"] = {**fields["limits"], "tokens": 400_000}
    settings = runtime.StepSettings(
        allowance_tokens=allowance, provider="claude", model_tier="standard",
        overhead_tokens=0,
        requested=RequestedModel(tier="standard", model="sonnet", effort="medium"))
    return runtime.run_model_step_once(
        runtime.ModelStep("implement", ("request",), fields), {"request": goal},
        settings=settings, run_store=store, run_id=sup.BUILD, workspace=workspace,
        install_root=install_root, output_dir=workspace / "results")


def test_a_damaged_answer_is_asked_for_once_more_with_its_fault(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: criterion
    valid, damaged, pos = _damaged()
    calls = _boundary(monkeypatch, [damaged, valid])
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    _drive(tmp_path, deployed, store)

    assert len(calls) == 2
    for call in calls:
        assert call["argv"][call["argv"].index("--model") + 1] == "sonnet"
    assert "## refused_answer" not in calls[0]["input"]
    assert "## refused_answer" in calls[1]["input"]
    assert build.assignment(build.CODER)["goal"] in calls[1]["input"]
    assert f"char {pos}" in calls[1]["input"]


def test_both_calls_are_recorded_and_the_second_answer_is_used(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: seam
    valid, damaged, _pos = _damaged()
    calls = _boundary(monkeypatch, [damaged, valid])
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    _drive(tmp_path, deployed, store)

    runs = store.read_step_runs(sup.BUILD)
    assert [s.outcome for s in runs] == ["failed", "completed"]
    recorded = sup.records(store, sup.BUILD)
    assert len(recorded) == 2
    for number, record in enumerate(recorded, start=1):
        used = _usage(number)
        assert [record["input_tokens"], record["output_tokens"], record["cache_write_tokens"],
                record["cache_read_tokens"]] == [
            used["input_tokens"], used["output_tokens"],
            used["cache_creation_input_tokens"], used["cache_read_input_tokens"]]
    totals = sup.shown(store, sup.BUILD)["totals"]
    for name in sup.COUNTS:
        assert totals[name] == sum(r[name] for r in recorded)
    done = runtime.completed_step(store, sup.BUILD, "implement")
    assert done is not None and done.id == runs[1].id

    again = _boundary(monkeypatch, [valid])
    _drive(tmp_path, deployed, store)
    assert len(calls) == 2 and again == []


def test_a_second_damaged_answer_stops_without_a_third_call(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: boundary
    _valid, damaged, _pos = _damaged()
    calls = _boundary(monkeypatch, [damaged])
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, store)

    assert len(calls) == 2
    assert [s.outcome for s in store.read_step_runs(sup.BUILD)] == ["failed", "failed"]
    results = tmp_path / f"consumer for {build.CODER}" / "results"
    assert not results.exists() or build.published(results) == []


@pytest.mark.parametrize(("answer", "raised"), [
    ("no object here", OutputRejectedError),
    (build.reply(build.CODER, evidence={**build.UNOBSERVED, "available": True}),
     OutputRejectedError),
    ({"is_error": True, "result": "boom"}, ProviderUnavailableError),
    ("I cannot do {this} without the file.", OutputRejectedError),
], ids=["no-object", "claimed-run", "provider-error", "prose-with-a-stray-brace"])
def test_other_refusals_are_not_asked_for_again(
        tmp_path, deployed, monkeypatch, answer, raised):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: discrimination
    calls = _boundary(monkeypatch, [answer])
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    with pytest.raises(raised):
        _drive(tmp_path, deployed, store)

    assert len(calls) == 1
    assert [s.outcome for s in store.read_step_runs(sup.BUILD)] == ["failed"]


def test_no_repeat_when_cancelled_or_over_the_allowance(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: boundary
    _valid, damaged, _pos = _damaged()

    # Case allowance: measure the first call of an unconstrained pair of damaged answers.
    calls = _boundary(monkeypatch, [damaged])
    first = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)
    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, first)
    measured = math.ceil(len((calls[0]["system"] + calls[0]["input"]).encode("utf-8")) / 2)

    calls = _boundary(monkeypatch, [damaged])
    second = sup.new_run(FileRunStore(tmp_path / "root allowance"), sup.BUILD)
    with pytest.raises(ModelStepStopped):
        _drive(tmp_path, deployed, second, allowance=measured)
    assert len(calls) == 1

    # Case cancel: the run is cancelled while the first call is running.
    cancel_store = sup.new_run(FileRunStore(tmp_path / "root cancel"), sup.BUILD)

    def cancel() -> None:
        record = cancel_store.get_run(sup.BUILD)
        assert cancel_store.compare_and_update(
            record.model_copy(update={"cancel": CancelInfo(by="test", at=utc_now())}),
            record.state_revision)

    calls = _boundary(monkeypatch, [damaged], during=cancel)
    with pytest.raises(ModelStepRunCancelled):
        _drive(tmp_path, deployed, cancel_store)
    assert len(calls) == 1


def test_a_damaged_answer_with_a_corrected_object_behind_it_is_asked_for_once_more(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-v
    # angle: criterion
    _valid, damaged, _pos = _damaged()
    behind = f"# {build.AC_ID}\ndef availability(stock):\n    return 'behind'\n"
    corrected = build.reply(build.CODER, {build.TARGET: behind})
    wanted = f"# {build.AC_ID}\ndef availability(stock):\n    return 'asked'\n"
    both = f"{damaged}\n\nWait, that had a slip. Corrected object:\n\n{corrected}"
    calls = _boundary(monkeypatch, [both, build.reply(build.CODER, {build.TARGET: wanted})])
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = _drive(tmp_path, deployed, store)

    assert len(calls) == 2
    assert [s.outcome for s in store.read_step_runs(sup.BUILD)] == ["failed", "completed"]
    assert store.read_step_runs(sup.BUILD)[0].output["refused_answer"] == both
    published = Path(step.output["output_dir"]) / build.TARGET
    assert published.read_text(encoding="utf-8") == wanted, "only the second call's answer counts"


@pytest.mark.parametrize(("answer", "repeated"), [
    ('{"output": {"files": ["a', True),
    ('```json\n{\n', True),
    ("{'output': {}, 'contents': {}}", True),
    ('[{"a": 1}', True),
    ('{"a": 1}\n{"a": 2}', True),
    ("I cannot do {this}.", False),
    ("Fill {name} and {other} first.", False),
    ('["a", "b"', False),
    ("no object here", False),
], ids=["cut-off", "cut-after-brace", "single-quotes", "cut-list", "two-objects",
        "stray-brace", "placeholders", "cut-list-without-object", "prose"])
def test_only_an_answer_that_holds_a_json_object_counts_as_damaged(answer, repeated):
    # covers: DK-900b-2-v
    # angle: discrimination
    with pytest.raises(OutputRejectedError) as refused:
        claude.read_answer(answer)

    step = model_step.ModelStep("implement", ("request",), {})
    assert (model_step.repeated_step(step, {"request": "r"}, refused.value) is not None) is repeated


def test_the_fault_is_told_before_the_drafts_of_a_revising_step():
    # covers: DK-900b-2-v
    # angle: seam
    with pytest.raises(OutputRejectedError) as refused:
        claude.read_answer('{"output": ')
    state = {"request": "r", "proposals": "a stored draft"}
    step = model_step.ModelStep("itpo_enrich", ("request", "proposals"), {})

    again, copied = model_step.repeated_step(step, state, refused.value)
    told, drafts = claude.set_drafts_apart(model_step._assemble(again, copied))

    assert "## refused_answer" in told
    assert "a stored draft" in drafts and "## refused_answer" not in drafts
    assert state == {"request": "r", "proposals": "a stored draft"}

