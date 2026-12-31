"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_i_allowance_stop
GOAL: Red-first tests of DK-900b-2-i: a model step over its allowance stops restartably before
    the model is called, and its context is never trimmed.
BUSINESS CONTEXT: ADR-084 Amendment 1 section 9.3: over the allowance is limit_exceeded (M3).
ARCHITECTURE: Offline, over a real file run store. The names the tests fix are listed in
    tests.kernel.model_step_support. No route graph or resume command exists yet, so "resume" is
    the step run again on the same run record.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.model_step_support import (
    ROOT,
    RUN_ID,
    STATE,
    ProviderSpy,
    config_file,
    make_store,
    recorded_count,
    run_step,
)


def test_step_over_its_allowance_does_not_call_the_model_and_has_no_usage(tmp_path, monkeypatch):
    # covers: DK-900b-2-i
    # angle: discrimination
    model_step = importlib.import_module("kernel.graphs.model_step")
    spy = ProviderSpy().install(monkeypatch)

    for tokens in (46_200, 40_001):
        folder = tmp_path / str(tokens)
        folder.mkdir()
        with recorded_count(tokens), pytest.raises(model_step.ModelStepStopped):
            run_step(folder)
        assert spy.calls == []
        written = [p.read_text(encoding="utf-8", errors="replace")
                   for p in (folder / "runroot").rglob("*") if p.is_file()]
        assert written and not any("input_tokens" in text for text in written)

    (tmp_path / "exact").mkdir()
    with recorded_count(40_000):
        result = run_step(tmp_path / "exact")
    assert len(spy.calls) == 1
    assert result.precall_tokens == result.context_budget_tokens == 40_000


def test_restartable_stop_names_step_allowance_and_assembled_size_and_resumes(
        tmp_path, monkeypatch):
    # covers: DK-900b-2-i
    # angle: criterion
    model_step = importlib.import_module("kernel.graphs.model_step")
    spy = ProviderSpy().install(monkeypatch)
    store = make_store(tmp_path)

    with recorded_count(46_200), pytest.raises(model_step.ModelStepStopped) as stopped:
        run_step(tmp_path, store=store)

    record = store.get_run(RUN_ID)
    assert record.status == RunStatus.FAILED
    assert record.failure is not None
    failure = record.failure.model_dump()
    assert (failure["node"], failure["kind"], failure["restartable"], failure["attempt"]) == (
        "implement", "limit_exceeded", True, 1)
    assert (failure["allowance_tokens"], failure["measured_tokens"]) == (40_000, 46_200)
    for words in (failure["remedy"], str(stopped.value)):
        plain = words.replace(",", "")
        assert "implement" in plain and "40000" in plain and "46200" in plain
    assert stopped.value.failure.model_dump() == failure

    with recorded_count(46_200):
        result = run_step(tmp_path, store=store, config=config_file(tmp_path, allowance=50_000))

    assert (len(spy.calls), result.attempt, result.context_budget_tokens) == (1, 2, 50_000)
    resumed = store.get_run(RUN_ID)
    assert (resumed.status, resumed.failure) == (RunStatus.RUNNING, None)


def test_context_is_sent_whole_or_the_step_stops_never_trimmed(tmp_path, monkeypatch):
    # covers: DK-900b-2-i
    # angle: criterion
    model_step = importlib.import_module("kernel.graphs.model_step")
    spy = ProviderSpy().install(monkeypatch)
    long_value = "HEAD-MARK " + "x = 1\n" * 200_000 + " TAIL-MARK"
    state = {**STATE, "target_files": long_value}
    (tmp_path / "under").mkdir()

    with recorded_count(39_000):
        result = run_step(tmp_path / "under", state=state)

    sent = spy.calls[0]["assignment"]["goal"]
    assert sent.encode() == result.context.encode()
    assert "HEAD-MARK" in sent and "TAIL-MARK" in sent and sent.count("x = 1") == 200_000

    # With no recorded count the same text is counted locally, and it is far over 40,000.
    (tmp_path / "over").mkdir()
    with pytest.raises(model_step.ModelStepStopped):
        run_step(tmp_path / "over", state=state)
    assert len(spy.calls) == 1


_STOP = """
import json, sys
from pathlib import Path
from kernel.graphs import model_step
from kernel.standalone_agent import graph_node
from tests.kernel import model_step_support as s

folder = Path(sys.argv[1])
spy = graph_node.run_assignment = s.ProviderSpy()
store = s.make_store(folder)
try:
    with s.recorded_count(46200):
        s.run_step(folder, store=store)
except model_step.ModelStepStopped:
    pass
record = store.get_run(s.RUN_ID)
print(json.dumps({"status": record.status.value, "calls": len(spy.calls),
                  "failure": record.failure.model_dump(mode="json")}))
"""


def test_allowance_stop_is_reachable_in_a_subprocess_run(tmp_path):
    # covers: DK-900b-2-i
    # angle: reachability
    done = subprocess.run(
        [sys.executable, "-c", _STOP, str(tmp_path)], cwd=ROOT, capture_output=True,
        encoding="utf-8", errors="replace", timeout=300, check=False,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert done.returncode == 0, done.stderr[-3000:]
    answer = json.loads(done.stdout.splitlines()[-1])

    assert (answer["status"], answer["calls"]) == ("failed", 0)
    assert answer["failure"]["restartable"] is True
    assert answer["failure"]["kind"] == "limit_exceeded"
    # The record on disk is what a later process reads.
    saved = json.loads((tmp_path / "runroot/runs/gr-build-0301/run.json").read_text("utf-8"))
    assert saved["failure"]["measured_tokens"] == 46_200
