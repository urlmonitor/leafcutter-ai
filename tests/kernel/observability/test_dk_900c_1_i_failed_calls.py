"""DK-900c-1-i: a call that started and then failed is recorded as unknown, never as 0."""

from __future__ import annotations

import json
import shutil
import subprocess
from functools import partial
from types import SimpleNamespace

import pytest

from kernel.observability import run_usage
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent import cli
from kernel.standalone_agent.ba import claude_host
from kernel.standalone_agent.errors import OutputRejectedError, ProviderUnavailableError
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

COUNTED = {"input_tokens": 7100, "output_tokens": 7400,
           "cache_creation_input_tokens": 18300, "cache_read_input_tokens": 12400}


def _boundary(monkeypatch, run):
    """Replace only the claude process with `run`."""
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))


def _raising(error):
    def run(argv, **_kwargs):
        raise error

    return run


def _answering(stdout, code=0):
    return lambda argv, **_kwargs: subprocess.CompletedProcess(argv, code, stdout, "")


def _envelope(result, usage):
    return json.dumps({"type": "result", "subtype": "success", "is_error": False,
                       "num_turns": 1, "modelUsage": {sup.MODEL: {}}, "result": result,
                       "usage": usage})


def _failed(tmp_path, install_root, raised):
    """Run the live implement step expecting `raised`; return the store."""
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)
    with pytest.raises(raised):
        sup.run_live_step(tmp_path, install_root, store, "claude")
    return store


@pytest.mark.parametrize(("run", "raised", "said"), [
    (_raising(subprocess.TimeoutExpired("claude", 1)), ProviderUnavailableError, "time limit"),
    (_answering("", code=1), ProviderUnavailableError, "exited with code 1"),
    (_answering("not json"), ProviderUnavailableError, "unreadable CLI response"),
    (_raising(BrokenPipeError()), ProviderUnavailableError, "BrokenPipeError"),
], ids=["timeout", "exit", "broken-reply", "broken-pipe"])
def test_started_call_that_failed_is_recorded_as_unknown_with_the_reason(
        tmp_path, deployed, monkeypatch, run, raised, said):  # noqa: F811
    # covers: DK-900c-1-i
    _boundary(monkeypatch, run)

    store = _failed(tmp_path, deployed, raised)

    step = store.read_step_runs(sup.BUILD)[0]
    assert (step.node_id, step.outcome, step.model_called) == ("implement", "failed", True)
    record = sup.records(store, sup.BUILD)[0]
    assert [record[name] for name in sup.FIELDS] == [None] * 5
    assert (record["agent"], record["provider"]) == ("python-coder", "claude")
    assert said in record["unknown_reason"]
    totals = sup.shown(store, sup.BUILD)["totals"]
    assert totals["incomplete_steps"] == [step.id] and totals["total_tokens"] is None


def _missing_cli(monkeypatch):
    def find():
        raise ProviderUnavailableError("Claude Code executable is unavailable on PATH")

    monkeypatch.setattr(claude_host, "find_claude", find)


@pytest.mark.parametrize("arrange", [
    _missing_cli,
    lambda patch: _boundary(patch, _raising(FileNotFoundError("claude"))),
    lambda patch: _boundary(patch, _raising(PermissionError("claude"))),
], ids=["no-cli", "not-found", "not-executable"])
def test_call_that_never_started_records_no_call(
        tmp_path, deployed, monkeypatch, arrange):  # noqa: F811
    # covers: DK-900c-1-i
    arrange(monkeypatch)

    store = _failed(tmp_path, deployed, ProviderUnavailableError)

    assert store.read_step_runs(sup.BUILD) == []


def test_reported_usage_of_a_refused_answer_is_kept(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900c-1
    _boundary(monkeypatch, _answering(_envelope("not json", COUNTED)))

    store = _failed(tmp_path, deployed, OutputRejectedError)

    record = sup.records(store, sup.BUILD)[0]
    assert (record["total_tokens"], record["unknown_reason"]) == (45200, None)


@pytest.mark.parametrize(("block", "named", "known"), [
    ({k: v for k, v in COUNTED.items() if k != "output_tokens"}, "output_tokens",
     {"input_tokens": 7100, "output_tokens": None, "total_tokens": None}),
    ({**COUNTED, "cache_read_input_tokens": "many"}, "cache_read_input_tokens",
     {"cache_read_tokens": None, "cache_write_tokens": 18300, "output_tokens": 7400}),
], ids=["missing", "invalid"])
def test_partly_missing_usage_block_is_unknown_and_named(
        tmp_path, deployed, monkeypatch, block, named, known):  # noqa: F811
    # covers: DK-900c-1-i
    sup.fake_claude(monkeypatch, block)
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = sup.run_live_step(tmp_path, deployed, store, "claude")

    record = sup.records(store, sup.BUILD)[0]
    assert step.outcome == "completed"
    assert {name: record[name] for name in known} == known
    assert named in record["unknown_reason"]


def test_direct_agent_run_still_refuses_a_partly_missing_usage_block(
        tmp_path, deployed, monkeypatch, capsys):  # noqa: F811
    # covers: DK-900c-1-i
    sup.fake_claude(monkeypatch, {"input_tokens": 5})
    workspace = sup.build.build_workspace(tmp_path, sup.build.CODER)
    sup.build.put(workspace / "assignment.json",
                  json.dumps(sup.build.assignment(sup.build.CODER)))
    monkeypatch.chdir(workspace)
    capsys.readouterr()

    code = cli.main(["agent", "run", sup.build.CODER, "--provider", "claude", "--input",
                     "assignment.json", "--output", "results"], install_root=deployed)

    assert code == 3
    assert "output_tokens" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("route", ["build", "planning"])
def test_route_writes_no_second_row_for_a_recorded_call(
        tmp_path, deployed, monkeypatch, route):  # noqa: F811
    # covers: DK-900c-1-i
    _boundary(monkeypatch, _raising(subprocess.TimeoutExpired("claude", 1)))
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)
    try:
        sup.run_live_step(tmp_path, deployed, store, "claude")
    except ProviderUnavailableError as exc:
        cause = exc

    if route == "build":
        from kernel.graphs.build_run import drive
        from kernel.graphs.build_run.request import StageStop
        from kernel.graphs.build_run.state import RunEnv
        record_failure = drive.fail
    else:
        from kernel.graphs.planning import drive
        from kernel.graphs.planning.request import StageStop
        from kernel.graphs.planning.state import RunEnv
        record_failure = partial(drive._fail, values={})
    stop = StageStop("implement", kind="provider_unavailable", code="provider_unavailable",
                     remedy="timed out")
    stop.__cause__ = cause
    record_failure(RunEnv(sup.BUILD, tmp_path, store, store.run_dir(sup.BUILD)), stop)

    assert [s.outcome for s in store.read_step_runs(sup.BUILD)] == ["failed"]
    assert store.get_run(sup.BUILD).failure.node == "implement"
    assert run_usage.unknown_steps(store.read_step_runs(sup.BUILD))


def test_drafts_that_cannot_be_moved_are_not_a_model_call(tmp_path, monkeypatch):
    # covers: DK-900c-1-i
    from kernel.graphs.workspace_steps import models
    from kernel.graphs.build_run.request import StageStop
    from kernel.graphs.build_run.state import DRAFTS

    env = SimpleNamespace(run_id=sup.BUILD, run_dir=tmp_path / "run")
    (tmp_path / DRAFTS / sup.BUILD / "implement-1").mkdir(parents=True)

    def refuse(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", refuse)
    with pytest.raises(StageStop) as stopped:
        models._collect(env, tmp_path, "implement", 1)

    assert (stopped.value.code, stopped.value.model_called) == ("drafts_not_moved", False)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Started-then-failed calls and partial usage blocks, red first.
#   (#DK-900c-1-i)
# ====================================================================
