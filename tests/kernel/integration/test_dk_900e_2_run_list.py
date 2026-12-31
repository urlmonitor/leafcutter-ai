"""
MODULE: tests.kernel.integration.test_dk_900e_2_run_list
GOAL: Red-first tests of DK-900e-2: one run list and run status read from the runs' own records.
BUSINESS CONTEXT: An agent session, Atlas and a terminal must see the same runs in the same state.
ARCHITECTURE: Every case enters through kernel.standalone_agent.cli.main over real run folders.
    Names the tests fix for the implementation: kernel.graphs.run_control.COMMANDS (the one command
    table, keyed by command name, exposed unchanged as kernel.graphs.cli.COMMANDS) and
    kernel.graphs.run_control.atlas_can_answer (the one Atlas-can-answer fact).
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import subprocess
import sys

import pytest

from kernel.contracts import HostWorkRequest
from kernel.contracts.base import new_id
from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import (
    QUESTION_ID,
    QUESTION_TEXT,
    ROOT,
    THREE_RUNS,
    call,
    make_install,
    ok,
    snapshot,
    states,
    strings,
    write_question,
    write_run,
    write_three_runs,
)

SIX_WORDS = {
    "running": "running", "waiting_human": "waiting for a person",
    "waiting_host": "waiting for a host node", "completed": "completed",
    "failed": "failed", "cancelled": "cancelled",
}
NO_COMMAND_REASON = {"code": "no_terminal_answer_command",
                     "text": "This install has no terminal answer command."}


def _find_mapping(data, key):
    """Return every value stored under key anywhere in a JSON document."""
    found = []
    if isinstance(data, dict):
        found += [data[key]] if key in data else []
        data = list(data.values())
    if isinstance(data, list):
        for item in data:
            found += _find_mapping(item, key)
    return found


def test_every_run_state_is_one_of_the_six_and_every_store_status_maps(
    tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2
    # angle: criterion
    """Needs kernel/graphs/run_control.py and run_states.json, and the list and status commands."""
    install, log_root = make_install(tmp_path)
    expected = {status.value: status.value for status in RunStatus}
    expected.update({"partial": "failed", "blocked": "failed"})
    for raw in expected:
        run_id = f"run-{raw.replace('_', '-')}"
        store = write_run(log_root, run_id, RunStatus(raw))
        if raw == "waiting_human":
            write_question(store, run_id)
        if raw == "waiting_host":
            store.save_interaction(run_id, HostWorkRequest(
                id=new_id("int"), work_item_id=new_id("work"), operation="synthesize", goal="g",
                output_schema_id="leafcutter.findings.v1", state_revision=0))
    failure = {
        "node": "implement", "kind": "provider_unavailable", "code": "provider_unavailable",
        "attempt": 1, "input_fingerprint": "sha256:00", "handling": "M3", "restartable": True,
        "remedy": "log in to the provider", "artifact_paths": [], "step_answer": None,
        "provider": "claude",
    }
    write_run(log_root, "run-restartable", RunStatus.FAILED, failure=failure)
    gate = dict(failure, handling="M2", restartable=False)
    write_question(write_run(log_root, "run-gate", RunStatus.WAITING_HUMAN, failure=gate),
                   "run-gate")

    listed = states(ok(["list"], install, capsys))
    assert listed == {
        **{f"run-{raw.replace('_', '-')}": code for raw, code in expected.items()},
        "run-restartable": "failed", "run-gate": "waiting_human",
    }
    assert set(listed.values()) == set(SIX_WORDS)
    for raw in ("partial", "blocked"):
        status = ok(["status", f"run-{raw}"], install, capsys)
        assert status["status"] == "failed"
        assert status["reason"]["text"]

    table = json.loads((ROOT / "kernel/graphs/run_states.json").read_text(encoding="utf-8"))
    for code, words in SIX_WORDS.items():
        assert words in strings(table), f"words of {code} missing"
    assert "waiting_human" in _find_mapping(table, "paused_awaiting_input")

    from kernel.graphs import run_control

    resume = "leafcutter resume run-restartable"
    monkeypatch.delitem(run_control.COMMANDS, "resume", raising=False)
    without = ok(["status", "run-restartable"], install, capsys)
    assert _find_mapping(without, "restartable") == [True]
    assert resume not in strings(without)
    monkeypatch.setitem(run_control.COMMANDS, "resume",
                        copy.deepcopy(run_control.COMMANDS["status"]))
    assert resume in strings(ok(["status", "run-restartable"], install, capsys))


def test_status_of_a_waiting_run_names_finished_step_waiting_step_and_question(
    tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2
    # angle: criterion
    """Status must name both step records, the pending question verbatim and where to answer."""
    install, log_root = make_install(tmp_path)
    write_three_runs(log_root)
    answers = []
    for caller, marker in (("agent", "1"), ("atlas", None), ("terminal", None)):
        cwd = tmp_path / caller
        cwd.mkdir()
        monkeypatch.chdir(cwd)
        if marker:
            monkeypatch.setenv("CLAUDECODE", marker)
        else:
            monkeypatch.delenv("CLAUDECODE", raising=False)
        code, status, out = call(["status", "gr-plan-0203"], install, capsys)
        assert code == 0, out
        answers.append(out)

    assert answers[0] == answers[1] == answers[2]
    assert status["run_id"] == "gr-plan-0203"
    assert status["status"] == "waiting_human"
    assert len(status["steps"]) == 2
    steps = [set(strings(step)) for step in status["steps"]]
    assert sum({"assemble_context", "passed"} <= step for step in steps) == 1
    assert sum({"design_tests", "waiting"} <= step for step in steps) == 1
    assert len(status["pending_interactions"]) == 1
    pending = set(strings(status["pending_interactions"][0]))
    assert {QUESTION_ID, QUESTION_TEXT} <= pending
    assert pending & {"person", "human"}, "the question must be addressed to the person"
    assert set(status["where_to_answer"]) == {"terminal", "atlas", "reason"}


def test_list_and_status_start_no_step_call_no_model_and_open_no_checkpoint(
    tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2
    # angle: criterion
    """Reading leaves every file untouched, opens no database and imports no LangGraph."""
    install, log_root = make_install(tmp_path)
    write_three_runs(log_root)
    (log_root / "runs" / "gr-plan-0203" / "checkpoints.sqlite").write_bytes(b"not a database")
    before = snapshot(log_root)

    def _no_database(*args, **kwargs):
        raise AssertionError("a checkpoint database was opened")

    monkeypatch.setattr(sqlite3, "connect", _no_database)
    listed = states(ok(["list"], install, capsys))
    assert listed == {run_id: status.value for run_id, status in THREE_RUNS.items()}
    ok(["status", "gr-plan-0203"], install, capsys)
    assert snapshot(log_root) == before

    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from kernel.standalone_agent.cli import main\n"
        f"root = Path({str(install)!r})\n"
        "assert main(['list'], install_root=root) == 0\n"
        "assert main(['status', 'gr-plan-0203'], install_root=root) == 0\n"
        "loaded = [m for m in sys.modules if m.split('.')[0] in ('langgraph', 'aiosqlite')]\n"
        "assert not loaded, loaded\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=60, env=dict(os.environ, PYTHONPATH=str(ROOT)),
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert snapshot(log_root) == before


def test_all_waiting_for_a_person_runs_appear_in_the_one_run_list_and_no_second_list_exists(
    tmp_path, capsys,
):
    # covers: DK-900e-2
    # angle: criterion
    """The list marks exactly the three waiting runs; no other command enumerates runs."""
    install, log_root = make_install(tmp_path)
    waiting = {"run-wait-1", "run-wait-2", "run-wait-3"}
    for run_id in sorted(waiting):
        write_question(write_run(log_root, run_id, RunStatus.WAITING_HUMAN), run_id)
    write_run(log_root, "run-going", RunStatus.RUNNING)
    write_run(log_root, "run-done", RunStatus.COMPLETED)

    listed = states(ok(["list"], install, capsys))
    assert len(listed) == 5
    assert {run_id for run_id, state in listed.items() if state == "waiting_human"} == waiting

    from kernel.graphs import cli as graphs_cli
    from kernel.graphs import run_control

    assert {"list", "status"} <= set(run_control.COMMANDS)
    assert graphs_cli.COMMANDS is run_control.COMMANDS
    for name in set(run_control.COMMANDS) - {"list", "status"}:
        assert "runs" not in call([name], install, capsys)[1], f"{name} is a second list"
    code, refusal, _ = call(["waiting"], install, capsys)
    assert code != 0
    assert "runs" not in refusal
    assert refusal["reason"]["code"]
    assert "waiting" in refusal["reason"]["text"]


def test_status_names_atlas_as_an_answer_place_only_when_the_install_can_take_the_answer(
    tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2
    # angle: discrimination
    """Cross the command table (answer entry or not) with the Atlas-can-answer fact."""
    install, log_root = make_install(tmp_path)
    write_three_runs(log_root)
    assert ok(["status", "gr-plan-0203"], install, capsys)["where_to_answer"] is not None

    from kernel.graphs import run_control

    real_fact = run_control.atlas_can_answer
    for has_entry in (True, False):
        if has_entry:
            monkeypatch.setitem(run_control.COMMANDS, "answer",
                                copy.deepcopy(run_control.COMMANDS["status"]))
        else:
            monkeypatch.delitem(run_control.COMMANDS, "answer", raising=False)
        for fact in ("true", "false", "absent"):
            replacement = {"true": lambda *a, **k: True, "false": lambda *a, **k: False,
                           "absent": real_fact}[fact]
            monkeypatch.setattr(run_control, "atlas_can_answer", replacement)
            blocks = []
            for marker in ("1", None):
                if marker:
                    monkeypatch.setenv("CLAUDECODE", marker)
                else:
                    monkeypatch.delenv("CLAUDECODE", raising=False)
                blocks.append(ok(["status", "gr-plan-0203"], install, capsys)["where_to_answer"])
            block = blocks[0]
            case = f"entry={has_entry} fact={fact}"
            assert blocks[1] == block, case
            if not has_entry:
                assert block == {"terminal": None, "atlas": None,
                                 "reason": NO_COMMAND_REASON}, case
                continue
            assert block["terminal"] == {"command": "leafcutter answer"}, case
            assert block["reason"] is None, case
            if fact == "true":
                assert set(block["atlas"]) == {"how_to_open"}, case
                assert block["atlas"]["how_to_open"], case
            else:
                assert block["atlas"] is None, case


def test_status_without_a_terminal_answer_command_names_no_place_and_says_so(
    tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2
    # angle: discrimination
    """Without an answer entry no place is named, even when Atlas could take the answer."""
    install, log_root = make_install(tmp_path)
    write_three_runs(log_root)
    assert "where_to_answer" in ok(["status", "gr-plan-0203"], install, capsys)

    from kernel.graphs import run_control

    monkeypatch.delitem(run_control.COMMANDS, "answer", raising=False)
    monkeypatch.setattr(run_control, "atlas_can_answer", lambda *a, **k: True)
    status = ok(["status", "gr-plan-0203"], install, capsys)
    assert status["where_to_answer"] == {
        "terminal": None, "atlas": None, "reason": NO_COMMAND_REASON}
    assert QUESTION_ID in strings(status["pending_interactions"])
    assert not [text for text in strings(status) if "leafcutter answer" in text]
    assert ok(["status", "gr-build-0301"], install, capsys)["where_to_answer"] is None


@pytest.mark.parametrize("run_id", ["no-such-run", "../gr-plan-0203", "a b"])
def test_status_of_a_run_that_does_not_exist_is_refused_never_shown_as_unreadable(
    tmp_path, capsys, run_id,
):
    # covers: DK-900e-2
    # angle: failure
    """An id that cannot name a run folder was never issued, so it is refused like an unknown one."""
    install, log_root = make_install(tmp_path)
    write_three_runs(log_root)
    code, answer, _ = call(["status", run_id], install, capsys)
    assert code == 2
    assert answer["reason"]["code"] == "run_not_found"
    assert set(answer) == {"reason"}


@pytest.fixture(autouse=True)
def _outside_the_checkout(tmp_path, monkeypatch):
    """Run every case from a folder outside the checkout."""
    monkeypatch.chdir(tmp_path)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2)
# ====================================================================
