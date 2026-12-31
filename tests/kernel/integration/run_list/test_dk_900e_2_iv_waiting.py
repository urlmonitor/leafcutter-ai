"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iv_waiting
GOAL: Red-first tests of DK-900e-2-iv: whom a decision run waits for, and for what.
BUSINESS CONTEXT: A run that waits for the agent session must not send the person anywhere.
ARCHITECTURE: Recorded runs from _runs; the party at the head of the kernel's queue counts.
"""

from __future__ import annotations

import pytest

from kernel.contracts.interaction import Rejection
from tests.kernel.integration.run_list._reading import entries, status_of
from tests.kernel.integration.run_list._runs import (
    SUMMARY_ID,
    WAITING_AGENT,
    agent_run,
    answer,
    at,
    event,
    host_packet,
    instant,
    opened,
    question,
    record,
    started_event,
)
from tests.kernel.run_list_support import ROOT, make_install, strings

DEAD = "int-000000000000dead"
NEWER = "int-0000000000000001"


def _agent_waiting(work: str, work_text: str, interaction_id: str) -> dict[str, str | None]:
    """Return the waiting_on block of a run waiting for the agent session."""
    return {"party": "agent_session", "party_text": "the agent session",
            "interaction_id": interaction_id, "work": work, "work_text": work_text,
            "question_line": None}


@pytest.mark.parametrize(("operation", "words"), [
    ("synthesize_evidence", "an evidence summary"), ("bounded_research", "research"),
    ("generate_options", "ideas"), ("decompose_goal", None), ("formulate_question", None),
    ("build_query", None), ("interpret_retrieval_needs", None),
    ("frobnicate_the_thing", "frobnicate the thing"), ("rejected_once", None),
])
def test_run_waiting_for_the_agent_session_names_it_and_the_work_in_words(
    tmp_path, capsys, operation, words,
):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    packet = {}
    if operation == "rejected_once":  # a faulty answer keeps the id and stays open
        operation, words = "synthesize_evidence", "an evidence summary"
        packet = {"rejections": [Rejection(code="invalid", message="made up")]}
    agent_run(log_root, operation=operation, **packet)
    entry = entries(install, capsys)[WAITING_AGENT]
    assert entry["status"] == "waiting_host"
    text = entry["waiting_on"]["work_text"]
    if words is None:  # the wording is free, but it is words and lives in the data file
        assert text and "_" not in text and text != operation.replace("_", " ")
        table = (ROOT / "kernel" / "graphs" / "run_states.json").read_text(encoding="utf-8")
        assert f'"{text}"' in table
    else:
        assert text == words
    assert entry["waiting_on"] == _agent_waiting(operation, text, SUMMARY_ID)
    assert entry["waiting_for"] == f"the agent session: {text}"


@pytest.mark.parametrize("case", ["newer_open", "nothing_open", "later_answer"])
def test_interaction_closed_by_exhausted_repairs_is_not_awaited(tmp_path, capsys, case):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    run_id = WAITING_AGENT
    store = record(log_root, run_id, "waiting_host", updated=30, name="n", run_kind="decision")
    started_event(store, run_id)
    host_packet(store, run_id, DEAD, "bounded_research", 2,
                rejections=[Rejection(code="invalid", message="made up")])
    opened(store, run_id, 1, DEAD, 2, "host")
    event(store, run_id, 2, "interaction.repair_exhausted", 9, "invalid", interaction_id=DEAD)
    if case == "newer_open":
        host_packet(store, run_id, NEWER, "synthesize_evidence", 10)
        opened(store, run_id, 3, NEWER, 10, "host")
    if case == "later_answer":
        host_packet(store, run_id, NEWER, "synthesize_evidence", 6)
        opened(store, run_id, 3, NEWER, 6, "host")
        answer(store, run_id, NEWER, 11, person=False)

    entry = entries(install, capsys)[run_id]
    status = status_of(run_id, install, capsys)
    pending = [item["interaction_id"] for item in status["pending_interactions"]]
    if case == "newer_open":
        assert entry["waiting_on"] == _agent_waiting(
            "synthesize_evidence", "an evidence summary", NEWER)
        assert entry["waiting_for"] == "the agent session: an evidence summary"
        assert pending == [NEWER]
        assert instant(entry["last_change_at"]) == at(10)
    else:
        assert entry["status"] == "running"
        assert entry["waiting_for"] is None and entry["waiting_on"] is None
        assert pending == []
        assert instant(entry["last_change_at"]) == at(9 if case == "nothing_open" else 11)


HEAD = "int-ffffffffffffffff"
BEHIND = "int-0000000000000002"
SECOND = "int-0000000000000001"


@pytest.mark.parametrize("case", ["work_first", "question_first", "head_answered"])
def test_waiting_run_is_waiting_only_on_the_head_of_the_queue(tmp_path, capsys, case):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    run_id = WAITING_AGENT
    stored = "waiting_human" if case == "question_first" else "waiting_host"
    store = record(log_root, run_id, stored, updated=7, name="n", run_kind="decision")
    started_event(store, run_id)
    if case == "question_first":
        question(store, run_id, HEAD, 5, "Which made-up file?\nSecond line.")
        opened(store, run_id, 1, HEAD, 5, "human")
        host_packet(store, run_id, BEHIND, "synthesize_evidence", 5)
        opened(store, run_id, 2, BEHIND, 5, "host")
    else:
        host_packet(store, run_id, HEAD, "synthesize_evidence", 5)
        opened(store, run_id, 1, HEAD, 5, "host")
        question(store, run_id, BEHIND, 5, "Which made-up file?")
        opened(store, run_id, 2, BEHIND, 5, "human")
        host_packet(store, run_id, SECOND, "bounded_research", 5)
        opened(store, run_id, 3, SECOND, 5, "host")
    if case == "head_answered":
        answer(store, run_id, HEAD, 20, person=False)

    entry = entries(install, capsys)[run_id]
    status = status_of(run_id, install, capsys)
    pending = status["pending_interactions"]
    if case == "head_answered":
        assert entry["status"] == "running"
        assert entry["waiting_for"] is None and entry["waiting_on"] is None
        assert pending == [] and status["where_to_answer"] is None
        return
    assert [item["interaction_id"] for item in pending] == [HEAD]
    assert entry["waiting_on"]["interaction_id"] == HEAD
    assert status["waiting_on"] == entry["waiting_on"]
    item = pending[0]
    assert instant(item.pop("asked_at")) == at(5)
    if case == "work_first":
        assert entry["status"] == "waiting_host"
        assert item == {"interaction_id": HEAD, "party": "agent_session",
                        "party_text": "the agent session", "work": "synthesize_evidence",
                        "work_text": "an evidence summary", "question": None}
        assert status["where_to_answer"] is None
        assert BEHIND not in strings(pending)
        assert BEHIND in strings(status["history"])
    else:
        assert entry["status"] == "waiting_human"
        assert item == {"interaction_id": HEAD, "party": "person", "party_text": "the person",
                        "work": None, "work_text": None,
                        "question": "Which made-up file?\nSecond line."}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-iv)
# ====================================================================
