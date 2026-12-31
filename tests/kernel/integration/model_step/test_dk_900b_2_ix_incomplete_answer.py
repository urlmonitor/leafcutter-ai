"""DK-900b-2-ix: which refused answers of a build step are asked for once more, and which not."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest

from kernel.contracts.base import utc_now
from kernel.contracts.capability import RequestedModel
from kernel.graphs import runtime
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.persistence.base import CancelInfo
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent import runner
from kernel.standalone_agent.errors import OutputRejectedError
from tests.kernel import run_usage_support as sup
from tests.kernel.integration.model_step.test_dk_900b_2_v_asked_once_more import (
    LARGE, _boundary, _usage,
)
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture: the install root)

CODER, WRITER = build.CODER, build.WRITER
UNLISTED = "unit_tests/shop/_empty_note.txt"
FOREIGN = "src/shop/foreign.py"
SECOND_TEST = "unit_tests/shop/test_second_live.py"


def _answer(role, *, without=(), output=None, contents=None) -> str:
    """A valid answer of the role with single parts added, replaced or left out."""
    data = json.loads(build.reply(role))
    data["output"].update(output or {})
    data["contents"].update(contents or {})
    for path in without:
        *parents, last = path.split("/", 1)
        del (data[parents[0]] if parents else data)[last]
    return json.dumps(data)


def _files(role, files: dict[str, str]) -> str:
    """An answer that lists exactly the files it gives a text for."""
    return build.reply(role, files)


def _store(tmp_path, name="root"):
    return sup.new_run(FileRunStore(tmp_path / name), sup.BUILD)


def _drive(tmp_path, install_root, store, role=CODER, allowance=LARGE):
    """Run the build step of a role as a route does."""
    workspace = build.build_workspace(tmp_path, role)
    fields = build.assignment(role)
    goal = fields.pop("goal")
    fields["limits"] = {**fields["limits"], "tokens": 400_000}
    settings = runtime.StepSettings(
        allowance_tokens=allowance, provider="claude", model_tier="standard", overhead_tokens=0,
        requested=RequestedModel(tier="standard", model="sonnet", effort="medium"))
    return runtime.run_model_step_once(
        runtime.ModelStep("implement", ("request",), fields), {"request": goal},
        settings=settings, run_store=store, run_id=sup.BUILD, workspace=workspace,
        install_root=install_root, output_dir=workspace / "results")


def _outcomes(store) -> list[str]:
    return [step.outcome for step in store.read_step_runs(sup.BUILD)]


def _published(tmp_path, role) -> list[str]:
    results = tmp_path / f"consumer for {role}" / "results"
    return build.published(results) if results.exists() else []


INCOMPLETE = {
    "text-of-an-unlisted-file": (WRITER, _answer(WRITER, contents={UNLISTED: ""}), UNLISTED),
    "listed-file-without-text": (
        CODER, _answer(CODER, without=[f"contents/{build.TARGET}"]), build.TARGET),
    "no-output": (CODER, _answer(CODER, without=["output"]), "'output' and 'contents'"),
    "no-contents": (WRITER, _answer(WRITER, without=["contents"]), "'output' and 'contents'"),
    "no-frame-at-all": (CODER, json.dumps({"nope": 1}), "'output' and 'contents'"),
    "contents-no-object": (
        CODER, json.dumps({**json.loads(build.reply(CODER)), "contents": []}), "objects"),
    "no-file-list": (WRITER, _answer(WRITER, without=["output/tests"]), "'tests'"),
    "no-file": (CODER, _files(CODER, {}), "[]"),
    "no-evidence": (WRITER, _answer(WRITER, without=["output/red_evidence"]), "red_evidence"),
    "a-supplied-test-not-named": (
        CODER, _answer(CODER, without=["output/consumed_tests"]), "consumed_tests"),
    "file-breaks-off": (
        CODER, _files(CODER, {build.TARGET: f"# {build.AC_ID}\ndef availability("}),
        "not valid Python"),
    "no-criterion-id": (
        CODER, _files(CODER, {build.TARGET: "def availability(stock):\n    return 1\n"}),
        "not linked"),
    "file-without-a-test": (
        WRITER, _files(WRITER, {build.NEW_TEST: f"# {build.AC_ID}\n"}), "defines no test"),
}


@pytest.mark.parametrize(("role", "answer", "reason"), INCOMPLETE.values(), ids=INCOMPLETE)
def test_an_incomplete_answer_is_asked_for_once_more_with_the_reason(
        tmp_path, deployed, monkeypatch, role, answer, reason):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: criterion
    calls = _boundary(monkeypatch, [answer, build.reply(role)])
    store = _store(tmp_path)

    _drive(tmp_path, deployed, store, role)

    assert len(calls) == 2
    first, second = (call["input"] for call in calls)
    assert "## refused_answer" not in first
    told = json.loads(second)["goal"].split("## refused_answer", 1)[1]
    assert reason in told
    assert build.assignment(role)["goal"] in second
    for call in calls:
        assert call["argv"][call["argv"].index("--model") + 1] == "sonnet"
    assert _outcomes(store) == ["failed", "completed"]
    assert _published(tmp_path, role) == list(json.loads(build.reply(role))["contents"])


def test_both_calls_are_recorded_with_their_own_usage(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: seam
    refused = _answer(WRITER, contents={UNLISTED: ""})
    _boundary(monkeypatch, [refused, build.reply(WRITER)])
    store = _store(tmp_path)

    _drive(tmp_path, deployed, store, WRITER)

    recorded = sup.records(store, sup.BUILD)
    assert [[record[name] for name in sup.COUNTS] for record in recorded] == [
        list(_usage(number).values()) for number in (1, 2)]
    totals = sup.shown(store, sup.BUILD)["totals"]
    assert all(totals[name] == sum(record[name] for record in recorded) for name in sup.COUNTS)
    assert store.read_step_runs(sup.BUILD)[0].output["refused_answer"] == refused


def test_every_faulty_file_is_named(tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: boundary
    calls = _boundary(monkeypatch, [_files(WRITER, {
        build.NEW_TEST: f"# {build.AC_ID}\n",
        SECOND_TEST: f"# {build.AC_ID}\ndef test_second("}), build.reply(WRITER)])

    _drive(tmp_path, deployed, _store(tmp_path), WRITER)

    told = json.loads(calls[1]["input"])["goal"].split("## refused_answer", 1)[1]
    assert f"{build.NEW_TEST} defines no test" in told
    assert f"{SECOND_TEST} is not valid Python" in told


@pytest.mark.parametrize("second", [
    _answer(WRITER, contents={UNLISTED: ""}),
    _files(WRITER, {build.NEW_TEST: f"# {build.AC_ID}\n"}),
    build.reply(WRITER)[:-2],
], ids=["the-same-fault", "another-fault", "damaged-json"])
def test_a_second_refused_answer_stops_without_a_third_call(
        tmp_path, deployed, monkeypatch, second):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: discrimination
    calls = _boundary(monkeypatch, [_answer(WRITER, contents={UNLISTED: ""}), second])
    store = _store(tmp_path)

    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, store, WRITER)

    assert len(calls) == 2
    assert _outcomes(store) == ["failed", "failed"]
    assert _published(tmp_path, WRITER) == []


CLAIMED = {**build.UNOBSERVED, "available": True, "report": "1 passed"}
OTHER_REFUSALS = {
    "undeclared-place": (CODER, _files(CODER, {FOREIGN: build.code_text()}), FOREIGN),
    "protected-place": (
        CODER, _files(CODER, {".leafcutter/scripts/hook.py": build.code_text()}), "Forbidden proposal path"),
    "production-code-of-a-test-writer": (
        WRITER, _files(WRITER, {build.TARGET: build.code_text()}), "Only designed test files"),
    "undeclared-place-beside-an-incomplete-file": (
        CODER, _files(CODER, {build.TARGET: "", FOREIGN: build.code_text()}), FOREIGN),
    "undeclared-place-beside-an-unnamed-test": (
        CODER, _answer(CODER, output={"files": [FOREIGN], "consumed_tests": []},
                       contents={FOREIGN: build.code_text()},
                       without=[f"contents/{build.TARGET}"]), FOREIGN),
    "claimed-run": (CODER, build.reply(CODER, evidence=CLAIMED), "No run was observed"),
    "unknown-field": (CODER, _answer(CODER, output={"commit": "now"}), "commit"),
    "no-object": (CODER, json.dumps(["output", "contents"]), "'output' and 'contents'"),
}


@pytest.mark.parametrize(("role", "answer", "reason"), OTHER_REFUSALS.values(), ids=OTHER_REFUSALS)
def test_any_other_refusal_is_not_asked_for_again(
        tmp_path, deployed, monkeypatch, role, answer, reason):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: discrimination
    calls = _boundary(monkeypatch, [answer])
    store = _store(tmp_path)

    with pytest.raises(OutputRejectedError, match=reason):
        _drive(tmp_path, deployed, store, role)

    assert len(calls) == 1
    assert _outcomes(store) == ["failed"]


def test_an_incomplete_answer_after_the_time_limit_is_not_asked_for_again(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: boundary
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(runner, "monotonic", lambda: clock.now)
    calls = _boundary(monkeypatch, [_files(WRITER, {build.NEW_TEST: f"# {build.AC_ID}\n"})],
                      during=lambda: setattr(clock, "now", 10_000.0))

    with pytest.raises(OutputRejectedError, match="time limit"):
        _drive(tmp_path, deployed, _store(tmp_path), WRITER)

    assert len(calls) == 1


def test_no_second_call_when_cancelled_or_over_the_allowance(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ix
    # angle: boundary
    incomplete = _answer(CODER, contents={UNLISTED: ""})
    calls = _boundary(monkeypatch, [incomplete])
    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, _store(tmp_path))
    measured = math.ceil(len((calls[0]["system"] + calls[0]["input"]).encode("utf-8")) / 2)

    calls = _boundary(monkeypatch, [incomplete])
    with pytest.raises(ModelStepStopped):
        _drive(tmp_path, deployed, _store(tmp_path, "root allowance"), allowance=measured)
    assert len(calls) == 1

    store = _store(tmp_path, "root cancel")

    def cancel() -> None:
        record = store.get_run(sup.BUILD)
        assert store.compare_and_update(
            record.model_copy(update={"cancel": CancelInfo(by="test", at=utc_now())}),
            record.state_revision)

    calls = _boundary(monkeypatch, [incomplete], during=cancel)
    with pytest.raises(ModelStepRunCancelled):
        _drive(tmp_path, deployed, store)
    assert len(calls) == 1
