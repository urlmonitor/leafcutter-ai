"""DK-900c-1-i, -2: every launched call leaves one record, and its reply is counted in full."""

from __future__ import annotations

import errno
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from kernel.graphs import run_control, runtime
from kernel.observability import run_usage
from kernel.persistence import MemoryRunStore
from kernel.persistence import run_store as run_store_module
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

COUNTED = {"input_tokens": 7100, "output_tokens": 7400,
           "cache_creation_input_tokens": 18300, "cache_read_input_tokens": 12400}
UNKNOWN = [None] * 5
REAL = json.loads((sup.ROOT / "tests/fixtures/dk_900c_claude_reply/reply.json").read_text(
    encoding="utf-8"))
OTHER = "claude-haiku-4-5"
FAILED = json.loads((sup.ROOT / "tests/fixtures/dk_900c_claude_reply/failed.json").read_text(
    encoding="utf-8"))


def _boundary(monkeypatch, run):
    """Replace only the claude process with `run`."""
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))


def _replying(monkeypatch, change, code=0):
    """Answer as the working fake does, after `change` has edited its envelope."""
    calls = sup.fake_claude(monkeypatch, dict(COUNTED))
    working = claude_host.subprocess.run

    def run(argv, **kwargs):
        envelope = json.loads(working(argv, **kwargs).stdout)
        change(envelope)
        return subprocess.CompletedProcess(argv, code, json.dumps(envelope), "")

    _boundary(monkeypatch, run)
    return calls


def _figures(record):
    return [record[name] for name in sup.FIELDS]


def _killed_child(folder: str, install_root: str) -> None:
    """Run the step in this process with a claude that is launched and never answers."""
    def hanging(argv, **_kwargs):
        print("launched", flush=True)
        time.sleep(120)

    with pytest.MonkeyPatch.context() as monkeypatch:
        _boundary(monkeypatch, hanging)
        root = Path(folder)
        sup.run_live_step(root, Path(install_root), FileRunStore(root / "root"), "claude")


def test_worker_killed_during_the_call_keeps_it_as_unknown_beside_the_new_one(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1-i
    sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)
    code = (f"import sys; from {__name__} import _killed_child; "
            "_killed_child(*sys.argv[1:])")
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), str(deployed)], cwd=sup.ROOT,
        stdout=subprocess.PIPE, encoding="utf-8")
    try:
        assert child.stdout.readline().strip() == "launched"
    finally:
        child.kill()
        child.wait(timeout=30)
        child.stdout.close()
    store = FileRunStore(tmp_path / "root")

    (dead,) = sup.records(store, sup.BUILD)
    assert _figures(dead) == UNKNOWN and dead["unknown_reason"]
    assert (dead["agent"], dead["provider"]) == ("python-coder", "claude")
    assert sup.shown(store, sup.BUILD)["totals"]["incomplete"] is True
    assert runtime.run_usage(store, sup.BUILD)["unknown_usage_steps"] == 1
    assert runtime.completed_step(store, sup.BUILD, "implement") is None
    assert run_control.recorded_steps(store.run_dir(sup.BUILD)) == []

    sup.fake_claude(monkeypatch, dict(COUNTED))
    again = tmp_path / "again"
    again.mkdir()
    done = sup.run_live_step(again, deployed, store, "claude")
    repeated = sup.run_live_step(tmp_path / "third", deployed, store, "claude")

    first, second = sup.records(store, sup.BUILD)
    assert _figures(first) == UNKNOWN
    assert second["output_tokens"] == 7400 and second["step_id"] == done.id == repeated.id
    assert [s["outcome"] for s in run_control.recorded_steps(store.run_dir(sup.BUILD))] == [
        "completed"]


def test_result_that_cannot_be_stored_leaves_the_call_as_unknown(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1-i
    sup.fake_claude(monkeypatch, dict(COUNTED))
    real = run_store_module.atomic_write_bytes

    def full(path, data):
        if re.search(rb'"outcome":\s*"completed"', data):
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, data)

    monkeypatch.setattr(run_store_module, "atomic_write_bytes", full)
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    with pytest.raises(OSError) as raised:
        sup.run_live_step(tmp_path, deployed, store, "claude")

    from kernel.observability import call_record

    assert call_record.already_recorded(raised.value), "a route must add no second record"
    (record,) = sup.records(store, sup.BUILD)
    assert _figures(record) == UNKNOWN and record["unknown_reason"]


@pytest.mark.parametrize(("change", "code", "raised"), [
    (lambda e: e["usage"].update(cache_read_input_tokens=900_000), 0, OutputRejectedError),
    (lambda e: e.pop("result"), 0, OutputRejectedError),
    (lambda e: e.update(subtype="error_max_turns", is_error=True, num_turns=2), 1,
     OutputRejectedError),
], ids=["over-budget", "no-text", "max-turns"])
def test_refused_reply_keeps_the_usage_it_reported(
        tmp_path, deployed, monkeypatch, change, code, raised):  # noqa: F811
    # covers: DK-900c-1-i
    _replying(monkeypatch, change, code)
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    with pytest.raises(raised):
        sup.run_live_step(tmp_path, deployed, store, "claude")

    (record,) = sup.records(store, sup.BUILD)
    assert (record["output_tokens"], record["cache_write_tokens"]) == (7400, 18300)
    assert record["input_tokens"] == 7100


def test_absent_cache_counts_are_unknown_and_named_in_a_route_step(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1-i
    sup.fake_claude(monkeypatch, {"input_tokens": 7100, "output_tokens": 7400})
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    sup.run_live_step(tmp_path, deployed, store, "claude")

    (record,) = sup.records(store, sup.BUILD)
    assert (record["cache_write_tokens"], record["cache_read_tokens"]) == (None, None)
    assert "cache_creation_input_tokens" in record["unknown_reason"]
    totals = sup.shown(store, sup.BUILD)["totals"]
    assert totals["total_tokens"] == 7400, "the known part stays in the sum"
    assert totals["incomplete"] is True


def _two_models(envelope):
    """The real reply's shape, with a second model beside the one that did the work."""
    (working,) = REAL["modelUsage"].values()
    envelope["usage"] = REAL["usage"]
    envelope["total_cost_usd"] = 0.0132
    envelope["modelUsage"] = {
        OTHER: {**working, "inputTokens": 900, "outputTokens": 60, "cacheReadInputTokens": 0,
                "cacheCreationInputTokens": 0, "costUSD": 0.005, "canonicalModel": OTHER},
        **REAL["modelUsage"]}


def test_totals_hold_every_model_and_the_record_names_the_working_one(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1
    _replying(monkeypatch, _two_models)
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = sup.run_live_step(tmp_path, deployed, store, "claude")

    (record,) = sup.records(store, sup.BUILD)
    assert record["model_id"] == sup.MODEL
    assert _figures(record) == [902, 64, 1014, 0, 1980], "each model once"
    assert record["other_models"] == [{
        "model_id": OTHER, "input_tokens": 900, "output_tokens": 60, "cache_write_tokens": 0,
        "cache_read_tokens": 0, "total_tokens": 960}]
    assert step.context_tokens == 1016, "another model's input is not this step's context"
    shown = sup.shown(store, sup.BUILD)
    assert shown["totals"]["total_tokens"] == 1980
    assert shown["steps"][0]["other_models"] == record["other_models"]
    assert step.usage[0].cost_usd == 0.0132


def test_the_real_reply_is_counted_once_and_lists_no_other_model(monkeypatch):
    # covers: DK-900c-1
    _boundary(monkeypatch, lambda argv, **_k: subprocess.CompletedProcess(
        argv, 0, json.dumps(REAL), ""))

    _, usage = claude_host.run_claude("role", "evidence", seconds=30, tokens=100_000)

    assert (usage.input_tokens, usage.output_tokens) == (1016, 4)
    assert usage.model_id == sup.MODEL
    assert "other_models" not in usage.model_dump(mode="json")


@pytest.mark.parametrize("make", [lambda folder: FileRunStore(folder), lambda _: MemoryRunStore()],
                         ids=["file", "memory"])
def test_run_whose_calls_reported_nothing_is_unknown_in_the_live_summary(tmp_path, make):
    # covers: DK-900c-2
    store = sup.new_run(make(tmp_path), sup.BUILD)
    step = runtime.record_step(
        store, sup.BUILD, "implement", "model", outcome="failed", model_called=True)

    summary = run_usage.live_summary(store)

    assert summary["run_ids"] == [sup.BUILD]
    assert [summary["totals"][name] for name in sup.FIELDS] == UNKNOWN
    assert summary["totals"]["incomplete"] is True
    assert summary["totals"]["incomplete_steps"] == [{"run_id": sup.BUILD, "step_id": step.id}]


def _failed_step(folder, install_root, monkeypatch, envelope):
    """Run the live step against a claude that exits 1 with `envelope`; return the store."""
    _boundary(monkeypatch, lambda argv, **_k: subprocess.CompletedProcess(
        argv, 1, json.dumps(envelope), ""))
    store = sup.new_run(FileRunStore(folder / "root"), sup.BUILD)
    with pytest.raises(ProviderUnavailableError):
        sup.run_live_step(folder, install_root, store, "claude")
    return store


@pytest.mark.parametrize(("name", "new", "write", "read"), [
    ("stream_error", 1000, 30, 4), ("stream_dropped", 2000, 60, 8),
])
def test_failed_reply_keeps_its_input_and_leaves_output_unknown(
        tmp_path, deployed, monkeypatch, name, new, write, read):  # noqa: F811
    # covers: DK-900c-1-i
    store = _failed_step(tmp_path, deployed, monkeypatch, FAILED[name])

    (record,) = sup.records(store, sup.BUILD)
    assert _figures(record) == [new, None, write, read, None]
    assert "call failed" in record["unknown_reason"]
    shown = sup.shown(store, sup.BUILD)
    assert shown["totals"]["incomplete_steps"] == [shown["steps"][0]["step_id"]]
    assert shown["totals"]["output_tokens"] is None
    assert runtime.run_usage(store, sup.BUILD)["unknown_usage_steps"] == 1


def test_failed_reply_of_nothing_but_zeros_reports_nothing(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1-i
    store = _failed_step(tmp_path, deployed, monkeypatch, FAILED["refused_request"])

    (record,) = sup.records(store, sup.BUILD)
    assert _figures(record) == UNKNOWN and record["unknown_reason"]


def test_reply_over_the_output_limit_is_final_and_complete(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1-i
    store = _failed_step(tmp_path, deployed, monkeypatch, FAILED["output_limit"])

    (record,) = sup.records(store, sup.BUILD)
    assert _figures(record) == [4000, 800, 120, 16, 4936]
    assert record["unknown_reason"] is None
    assert sup.shown(store, sup.BUILD)["totals"]["incomplete"] is False


def _denied_reads(monkeypatch, times):
    """Refuse the next `times` reads of a step record, as Windows does during a replace."""
    real, left = Path.read_text, [times]

    def read_text(path, *args, **kwargs):
        if path.name == "result.json" and left[0]:
            left[0] -= 1
            raise PermissionError(errno.EACCES, "Access is denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    return left


@pytest.mark.parametrize("reader", [
    lambda store: [s.outcome for s in store.read_step_runs(sup.BUILD)],
    lambda store: [s["outcome"] for s in run_control.recorded_steps(store.run_dir(sup.BUILD))],
], ids=["read-step-runs", "step-list"])
def test_reader_that_meets_a_replace_tries_again(tmp_path, monkeypatch, reader):
    # covers: DK-900c-1-i
    store = sup.new_run(FileRunStore(tmp_path), sup.BUILD)
    runtime.record_step(store, sup.BUILD, "implement", "code")
    left = _denied_reads(monkeypatch, 2)

    assert reader(store) == ["completed"]
    assert left == [0], "the reads were refused and repeated"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: A coder call may take three turns, and running out of them is a
#   refused answer. (#DK-900b-2-vi)
# - 2026-12-26 [python-coder]: Red-first tests of the review's points. (#DK-900c-1-i)
# ====================================================================
