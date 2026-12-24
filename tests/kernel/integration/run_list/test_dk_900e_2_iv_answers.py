"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iv_answers
GOAL: Red-first tests of DK-900e-2-iv: an answered run reads running; a broken file is named.
BUSINESS CONTEXT: The person must not be sent to a question that is already answered.
ARCHITECTURE: Recorded runs from _runs.
"""

from __future__ import annotations

from tests.kernel.integration.run_list._reading import entries, status_of
from tests.kernel.integration.run_list._runs import (
    ANSWERED,
    ANSWERED_ID,
    answered_run,
    at,
    instant,
)
from tests.kernel.run_list_support import make_install


def test_run_working_with_an_accepted_answer_reads_running_and_names_no_question(
    tmp_path, capsys,
):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    record_file = answered_run(log_root).run_dir(ANSWERED) / "run.json"
    before = record_file.read_bytes()
    entry = entries(install, capsys)[ANSWERED]
    assert entry["status"] == "running"
    assert entry["waiting_for"] is None and entry["waiting_on"] is None
    assert instant(entry["last_change_at"]) == at(20)
    status = status_of(ANSWERED, install, capsys)
    assert status["status"] == "running"
    assert status["pending_interactions"] == []
    assert status["where_to_answer"] is None
    assert record_file.read_bytes() == before


def test_unreadable_answer_or_interaction_file_is_never_shown_as_running(tmp_path, capsys):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    broken = {
        "run-000000000000000a": f"submissions/{ANSWERED_ID}.json",
        "run-000000000000000b": f"interactions/{ANSWERED_ID}.json",
        "run-000000000000000c": "events.jsonl",
    }
    torn = "run-000000000000000d"
    for run_id, name in broken.items():
        path = answered_run(log_root, run_id).run_dir(run_id) / name
        data = path.read_bytes()
        if name == "events.jsonl":  # an earlier line is broken, the last one is whole
            path.write_bytes(b'{"seq": 7, "ru\n' + data)
        else:
            path.write_bytes(data[: len(data) // 2])
    events = answered_run(log_root, torn).run_dir(torn) / "events.jsonl"
    with events.open("ab") as handle:
        handle.write(b'{"seq": 9, "run_id": "run-000000000000000d", "ki')

    listed = entries(install, capsys)
    for run_id, name in broken.items():
        entry = listed[run_id]
        assert entry["markers"] == ["unreadable"], run_id
        assert entry["status"] is None, run_id
        assert f"runs/{run_id}/{name}" in entry["reason"]["text"].replace("\\", "/"), run_id
        status = status_of(run_id, install, capsys)
        assert status["status"] is None, run_id
        assert status.get("history") != [], "never a run in which nothing happened"
    assert listed[torn]["markers"] == []
    assert listed[torn]["status"] == "running"
    history = status_of(torn, install, capsys)["history"]
    assert [item["kind"] for item in history] == ["started", "question_asked",
                                                  "question_answered"]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-iv)
# ====================================================================
