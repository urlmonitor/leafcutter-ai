"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iv_history
GOAL: Red-first tests of the DK-900e-2-iv history: only what a person can follow, in order.
BUSINESS CONTEXT: Internal bookkeeping would bury the few things that happened to the person.
ARCHITECTURE: Recorded runs from _runs. run_states.json classifies every event kind under
    "event_kinds" as {"<kind>": "history" | "internal"}.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.run_list._reading import status_of
from tests.kernel.integration.run_list._runs import (
    ANSWERED,
    ANSWERED_ID,
    APPROVAL_ID,
    QUESTION_FULL,
    RESEARCH_ID,
    WAITING_RESEARCHED,
    answered_run,
    at,
    event,
    instant,
    record,
    researched_run,
    started_event,
)
from tests.kernel.run_list_support import ROOT, make_install

HISTORY_KINDS = ("run.started", "run.finished", "run.cancelled", "interaction.opened",
                 "interaction.answered")
INTERNAL_KINDS = (
    "interaction.rejected", "interaction.repair_exhausted", "evidence.added",
    "context.recognized", "intent.assessed", "routing.assessed", "result.integrated",
    "result.rejected", "work_item.resumed", "work_item.retry", "work_item.blocked",
    "guard.tripped", "gap.recorded", "gap.record_failed", "gap.fallback_started",
    "split.bundle_judged", "split.not_started", "split.started", "split.not_offered",
    "split.proposed", "split.dependency_released", "split.abandoned", "split.closed",
)


def _rows(
    history: list[dict[str, Any]],
) -> list[tuple[datetime, str, str, str | None, str | None]]:
    """Return (at, kind, text, interaction_id, work) of every history entry."""
    return [(instant(h["at"]), h["kind"], h["text"], h["interaction_id"], h["work"])
            for h in history]


def _brand_new(install: Path, log_root: Path, capsys: Any) -> None:
    record(log_root, WAITING_RESEARCHED, "running", name="n", run_kind="decision")
    status = status_of(WAITING_RESEARCHED, install, capsys)
    assert _rows(status["history"]) == [(at(0), "started", "Started", None, None)]


def _answered_once(install: Path, log_root: Path, capsys: Any, flushed: bool) -> None:
    store = answered_run(log_root)
    if flushed:
        event(store, ANSWERED, 2, "interaction.answered", 20, "human", interaction_id=ANSWERED_ID)
    history = status_of(ANSWERED, install, capsys)["history"]
    answered = [row for row in _rows(history) if row[1] == "question_answered"]
    assert answered == [(at(20), "question_answered", "Question answered", ANSWERED_ID, None)]
    assert history[-1]["kind"] == "question_answered"


def _cancelled_once(install: Path, log_root: Path, capsys: Any, working: bool) -> None:
    run_id = WAITING_RESEARCHED
    store = record(log_root, run_id, "cancelled", updated=40, name="n", run_kind="decision",
                   cancel={"schema_version": "1.0", "by": "user", "at": at(15).isoformat()})
    started_event(store, run_id)
    event(store, run_id, 1_000_000_000, "run.cancelled", 15, "cancelled by user")
    if working:
        event(store, run_id, 1, "run.finished", 16, "cancelled")
    status = status_of(run_id, install, capsys)
    assert [h["kind"] for h in status["history"]] == ["started", "ended"]
    assert _rows(status["history"])[-1] == (at(15), "ended", "Cancelled", None, None)
    assert instant(status["last_change_at"]) == at(15)


CASES = ("full", "brand_new", "answer_unflushed", "answer_flushed", "cancelled_paused",
         "cancelled_working")


@pytest.mark.parametrize("case", CASES)
def test_history_lists_only_what_a_person_can_follow_in_the_order_it_happened(
    tmp_path, capsys, case,
):
    # covers: DK-900e-2-iv
    # angle: criterion
    install, log_root = make_install(tmp_path)
    if case == "brand_new":
        _brand_new(install, log_root, capsys)
        return
    if case.startswith("answer"):
        _answered_once(install, log_root, capsys, case == "answer_flushed")
        return
    if case.startswith("cancelled"):
        _cancelled_once(install, log_root, capsys, case == "cancelled_working")
        return
    store = researched_run(log_root)
    quiet = [k for k in INTERNAL_KINDS if k != "interaction.repair_exhausted"]
    for number, kind in enumerate(quiet):
        event(store, WAITING_RESEARCHED, 100 + number, kind, 1 + number * 0.4, "internal")
    event(store, WAITING_RESEARCHED, 200, "run.finished", 13, "completed")

    status = status_of(WAITING_RESEARCHED, install, capsys)
    assert _rows(status["history"]) == [
        (at(0), "started", "Started", None, None),
        (at(5), "work_asked", "Research asked for", RESEARCH_ID, "bounded_research"),
        (at(8.1), "work_received", "Research received", RESEARCH_ID, "bounded_research"),
        (at(12.1), "question_asked", "Question asked", APPROVAL_ID, None),
    ]
    assert [p["question"] for p in status["pending_interactions"]] == [QUESTION_FULL]


def test_every_event_kind_the_kernel_writes_is_listed_as_history_or_internal(tmp_path, capsys):
    # covers: DK-900e-2-iv
    # angle: criterion
    path = ROOT / "kernel" / "graphs" / "run_states.json"
    listed = json.loads(path.read_text(encoding="utf-8"))["event_kinds"]
    expected = {**{k: "history" for k in HISTORY_KINDS},
                **{k: "internal" for k in INTERNAL_KINDS}}
    assert listed == expected

    install, log_root = make_install(tmp_path)
    record(log_root, WAITING_RESEARCHED, "running", name="n", run_kind="decision")
    store = researched_run(log_root, "run-000000000000000e")
    event(store, "run-000000000000000e", 90, "kernel.made_up", 14, "something new happened")
    history = status_of("run-000000000000000e", install, capsys)["history"]
    assert history[-1]["kind"] == "other"
    assert history[-1]["text"] == "something new happened"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-iv)
# ====================================================================
