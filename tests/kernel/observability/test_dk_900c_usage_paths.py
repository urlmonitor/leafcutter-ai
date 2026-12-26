"""DK-900c-1, -1-i: the paths around the usage records: direct run, run total, refused and old steps."""

from __future__ import annotations

import json

import pytest

from kernel.graphs import runtime
from kernel.observability import call_record
from kernel.persistence import MemoryRunStore
from kernel.persistence.base import StepRun, StepServed
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent import cli
from kernel.standalone_agent.errors import OutputRejectedError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

KNOWN = (6200, 3900, 14800, 0)


def test_direct_agent_run_still_refuses_a_reply_without_usage(
        tmp_path, deployed, monkeypatch, capsys):  # noqa: F811
    # covers: DK-900c-1-i
    calls = sup.fake_claude(monkeypatch, None)
    workspace = sup.build.build_workspace(tmp_path, sup.build.CODER)

    sup.build.put(workspace / "assignment.json",
                  json.dumps(sup.build.assignment(sup.build.CODER)))
    monkeypatch.chdir(workspace)
    capsys.readouterr()

    code = cli.main(["agent", "run", sup.build.CODER, "--provider", "claude", "--input",
                     "assignment.json", "--output", "results"], install_root=deployed)
    receipt = json.loads(capsys.readouterr().out)

    assert len(calls) == 1
    assert (code, receipt["status"]) == (3, "failed")
    assert receipt["error"] == "Claude did not report token usage"


def test_run_total_says_how_many_steps_have_unknown_usage(tmp_path):
    # covers: DK-900c-1-i
    store = sup.new_run(FileRunStore(tmp_path), sup.BUILD)
    sup.add_step(store, sup.BUILD, "nr-1", "write_failing_tests", sup.usage_of(*KNOWN))
    assert "unknown_usage_steps" not in runtime.run_usage(store, sup.BUILD)

    sup.add_step(store, sup.BUILD, "nr-2", "implement", sup.missing_usage())
    runtime.record_step(store, sup.BUILD, "review", "model", outcome="failed", model_called=True)

    assert runtime.run_usage(store, sup.BUILD)["unknown_usage_steps"] == 2
    shown = sup.shown(store, sup.BUILD)
    assert shown["steps"][2]["total_tokens"] is None, "a call that kept no usage is not 0"
    assert shown["totals"]["incomplete_steps"] == [s["step_id"] for s in shown["steps"][1:]]


def test_refused_call_has_a_record_and_both_totals_count_it(tmp_path):
    # covers: DK-900c-1
    store = sup.new_run(FileRunStore(tmp_path), sup.BUILD)

    refusal = OutputRejectedError("refused")
    refusal.usage = [sup.usage_of(*KNOWN)]
    call_record.note_failed_call(refusal, agent="python-coder", provider="claude", started=True,
                                 reported=None)
    call_record.record_failed_call(
        call_record.CallRecord(store, sup.BUILD, "implement"), refusal)

    assert call_record.already_recorded(refusal)

    record = sup.records(store, sup.BUILD)[0]
    assert (record["agent"], record["provider"], record["total_tokens"]) == (
        "python-coder", "claude", 24900)
    total = runtime.run_usage(store, sup.BUILD)
    shown = sup.shown(store, sup.BUILD)["totals"]
    assert shown["total_tokens"] == sum(total[name] for name in ("input_tokens", "output_tokens"))


def _old_step(step_id: str) -> StepRun:
    return StepRun(
        id=step_id, node_id="implement", node_kind="model", model_called=True, context_tokens=0,
        state_keys_read=[], outcome="completed", usage=[sup.usage_of(*KNOWN)])


def test_step_stored_without_the_serving_record_still_loads_and_is_listed(tmp_path):
    # covers: DK-900c-1
    store = sup.new_run(FileRunStore(tmp_path), sup.BUILD)
    store.append_step_run(sup.BUILD, _old_step("nr-old"))
    written = next(store.run_dir(sup.BUILD).glob("*/attempt-*/result.json"))
    assert "served" not in written.read_text(encoding="utf-8")

    record = sup.records(FileRunStore(tmp_path), sup.BUILD)[0]

    assert (record["agent"], record["provider"], record["total_tokens"]) == (None, None, 24900)


@pytest.mark.parametrize("make", [lambda folder: FileRunStore(folder), lambda _: MemoryRunStore()],
                         ids=["file", "memory"])
def test_both_stores_annotate_a_step_once(tmp_path, make):
    # covers: DK-900c-1
    store = sup.new_run(make(tmp_path), sup.BUILD)
    store.append_step_run(sup.BUILD, _old_step("nr-1"))
    first = StepServed(agent="python-coder", provider="claude", usage_kind="live",
                       source="provider-response")

    assert store.annotate_step_run(sup.BUILD, "nr-1", first) is True
    second = first.model_copy(update={"agent": "it-po"})
    assert store.annotate_step_run(sup.BUILD, "nr-1", second) is False
    assert store.read_step_runs(sup.BUILD)[0].served == first
    with pytest.raises(LookupError):
        store.annotate_step_run(sup.BUILD, "nr-none", first)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Coder's tests of the paths the red tests do not reach. (#DK-900c-1)
# ====================================================================
