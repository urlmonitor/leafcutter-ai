"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iv_entry
GOAL: Red-first tests of the DK-900e-2-iv list entry: name, waiting line, times, reason, speed.
BUSINESS CONTEXT: A person must see what each decision run is about and why it stopped.
ARCHITECTURE: Recorded runs from _runs, read through the command surface.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_list._reading import entries, status_of
from tests.kernel.integration.run_list._runs import (
    APPROVAL_ID,
    CUT_NAME,
    ENTRY_KEYS,
    NAME,
    PARTIAL,
    QUESTION_LINE,
    STOP_REASON,
    STOPPED,
    UNNAMED,
    WAITING_RESEARCHED,
    at,
    event,
    instant,
    partial_run,
    record,
    report,
    researched_run,
    root_task,
    stopped_run,
    unnamed_run,
)
from tests.kernel.run_list_support import call, make_install


def test_list_entry_names_the_run_the_person_the_question_line_and_both_times(tmp_path, capsys):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    researched_run(log_root)
    entry = entries(install, capsys)[WAITING_RESEARCHED]
    got = {key: entry[key] for key in ENTRY_KEYS}
    got["started_at"] = instant(got["started_at"])
    got["last_change_at"] = instant(got["last_change_at"])
    assert got == {
        "run_id": WAITING_RESEARCHED, "name": NAME, "run_kind": "decision",
        "status": "waiting_human", "waiting_for": f"the person: {QUESTION_LINE}",
        "waiting_on": {"party": "person", "party_text": "the person",
                       "interaction_id": APPROVAL_ID, "work": None, "work_text": None,
                       "question_line": QUESTION_LINE},
        "started_at": at(0), "last_change_at": at(12), "reason": None,
    }
    assert entry["markers"] == []


def _without_end_reason(
    log_root: Path, run_id: str, status: str, limitations: list[str],
    errors: list[dict[str, Any]] | None = None,
) -> FileRunStore:
    """Write an ended run recorded without end_reason, with its report."""
    store = record(log_root, run_id, status, name=CUT_NAME, run_kind="decision", updated=4)
    event(store, run_id, 0, "run.started", 0.5, "x" * 200, task_id=root_task(run_id),
          work_item_id="work-0000000000000001")
    event(store, run_id, 2, "run.finished", 3, status)
    report(log_root, run_id, status, limitations, errors)
    return store


@pytest.mark.parametrize("case", ["end_reason", "blocked_event", "recorded_error", "nothing"])
def test_stopped_run_reads_failed_with_the_recorded_reason_and_a_cut_name(tmp_path, capsys, case):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    hint = "can_do: ask to decide between options"
    other = "unrelated: a note that names no cause"
    if case == "end_reason":
        stopped_run(log_root)
        report(log_root, STOPPED, "blocked", ["no_capability: another text", hint])
        expected = STOP_REASON
    elif case == "blocked_event":
        store = _without_end_reason(log_root, STOPPED, "blocked",
                                    [other, "no_capability: nothing can serve it", hint])
        event(store, STOPPED, 1, "work_item.blocked", 2, "no_capability")
        expected = {"code": "no_capability", "text": "nothing can serve it"}
    elif case == "recorded_error":
        _without_end_reason(log_root, STOPPED, "failed", [other],
                            [{"code": "provider_error", "message": "the provider gave up",
                              "retryable": False, "details": {}}])
        expected = {"code": "provider_error", "text": "the provider gave up"}
    else:
        _without_end_reason(log_root, STOPPED, "blocked", [other, hint])
        expected = None

    entry = entries(install, capsys)[STOPPED]
    assert entry["status"] == "failed"
    assert entry["name"] == CUT_NAME
    assert entry["waiting_for"] is None and entry["waiting_on"] is None
    if expected is None:
        assert entry["reason"]["code"] is None
        assert "no reason" in entry["reason"]["text"].lower()
        assert "unrelated" not in entry["reason"]["text"]
        assert "can_do" not in entry["reason"]["text"]
    else:
        assert entry["reason"] == expected


@pytest.mark.parametrize("marked", [True, False])
def test_run_recorded_before_names_is_listed_under_its_run_id(tmp_path, capsys, marked):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    store = unnamed_run(log_root)
    if not marked:  # the first event lacks the mark of a kernel decision run
        (store.run_dir(UNNAMED) / "events.jsonl").unlink()
        event(store, UNNAMED, 0, "run.started", 0.5, "Decide something older.")
    entry = entries(install, capsys)[UNNAMED]
    assert entry["markers"] == []
    assert entry["name"] == UNNAMED
    assert entry["status"] == "completed"
    assert entry["run_kind"] == ("decision" if marked else None)


@pytest.mark.parametrize("build", [stopped_run, partial_run], ids=["blocked", "partial"])
def test_status_of_a_failed_run_gives_the_same_reason_as_its_list_entry(tmp_path, capsys, build):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    build(log_root)
    run_id = STOPPED if build is stopped_run else PARTIAL
    entry = entries(install, capsys)[run_id]
    status = status_of(run_id, install, capsys)
    assert status["status"] == "failed"
    assert status["reason"] == entry["reason"]
    assert status["reason"]["text"]
    for key in ENTRY_KEYS:
        assert status[key] == entry[key], key
    assert status["steps"] is None
    assert status["pending_interactions"] == []
    assert status["where_to_answer"] is None
    assert status["history"][-1]["text"] == "Failed"
    assert status["history"][-1]["kind"] == "ended"


def test_list_and_status_of_100_decision_runs_answer_within_one_second(tmp_path, capsys):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    store = researched_run(log_root)
    for seq in range(10, 66):
        event(store, WAITING_RESEARCHED, seq, "evidence.added", 13, "ev")
    source = store.run_dir(WAITING_RESEARCHED)
    for number in range(1, 100):
        run_id = f"run-{number:016x}"
        target = source.parent / run_id
        shutil.copytree(source, target)
        for path in [p for p in target.rglob("*") if p.is_file()]:
            path.write_text(path.read_text(encoding="utf-8").replace(WAITING_RESEARCHED, run_id),
                            encoding="utf-8")
    assert len((source / "events.jsonl").read_text(encoding="utf-8").splitlines()) == 60

    for argv in (["list"], ["status", WAITING_RESEARCHED]):
        durations = []
        for _ in range(3):  # best of three: the bound is for an unloaded developer machine
            started = time.perf_counter()
            code, answer, out = call(argv, install, capsys)
            durations.append(time.perf_counter() - started)
            assert code == 0, out
        assert min(durations) < 1.0, f"{argv[0]}: {durations}"
        shown = answer["runs"] if argv[0] == "list" else [answer]
        assert len(shown) == (100 if argv[0] == "list" else 1)
        assert {(e["name"], e["status"]) for e in shown} == {(NAME, "waiting_human")}, \
            json.dumps(shown[0])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-iv)
# ====================================================================
