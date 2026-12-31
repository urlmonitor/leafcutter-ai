"""
MODULE: tests.kernel.integration.run_list._runs
GOAL: Made-up recorded decision runs, written with the real stores in the stored form, for the
    tests of DK-900e-2-ii and DK-900e-2-iv.
BUSINESS CONTEXT: The run list is read from the files of a run only, so the fixtures are those
    files. Every instant is distinct, so a time taken from the wrong record shows.
ARCHITECTURE: Builds on tests.kernel.run_list_support. run.json fields the record adds (name,
    run_kind, end_reason) are written into the serialized record by write_run.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from kernel.contracts import (
    Actor,
    ActorKind,
    HostWorkRequest,
    HumanQuestion,
    InteractionSubmission,
    schema_ids,
)
from kernel.contracts.base import new_id
from kernel.contracts.enums import RunStatus
from kernel.contracts.run import RunEvent
from kernel.persistence import FileArtifactStore
from kernel.persistence.base import SubmissionRecord
from kernel.persistence.run_store import FileRunStore
from tests.kernel.run_list_support import write_run

WAITING_RESEARCHED = "run-7c7d6474612b438b"
WAITING_AGENT = "run-2b4c6d8e0f1a3b5c"
ANSWERED = "run-6d8e0f1a2b3c4d5e"
STOPPED = "run-5c6d7e8f9a0b1c2d"
PARTIAL = "run-4e5f6a7b8c9d0e1f"
UNNAMED = "run-0a1b2c3d4e5f6a7b"

# The record writes q-approve-7c7d; the packet contract only takes <prefix>-<16 hex>.
APPROVAL_ID = "question-0000000000007c7d"
RESEARCH_ID = "int-00000000000007c1"
SUMMARY_ID = "int-00000000000002b4"
ANSWERED_ID = "question-00000000000006d8"

NAME = "Decide how decision records are filed."
QUESTION_LINE = ("Approve option [B] keep one YAML file per decision record, because the existing "
                 "tooling already reads YAML and a second format would need a second reader?")
QUESTION_FULL = f"{QUESTION_LINE}\nBase: two made-up notes.\nReply approve or reject."
CUT_NAME = "x" * 100 + "..."
STOP_REASON = {"code": "no_capability", "text": "Nothing here can serve this request."}
PART_REASON = {"code": "no_progress", "text": "The same evidence would be asked for again."}
ENTRY_KEYS = ("run_id", "name", "run_kind", "status", "waiting_for", "waiting_on", "started_at",
              "last_change_at", "reason")

_BASE = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


def at(minutes: float) -> datetime:
    """Return the instant `minutes` after the fixtures' first one."""
    return _BASE + timedelta(minutes=minutes)


def instant(text: str) -> datetime:
    """Parse an answer's time, which must be UTC ISO-8601."""
    assert isinstance(text, str), f"not a time: {text!r}"
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    assert value.utcoffset() == timedelta(0), f"not UTC: {text}"
    return value


def root_task(run_id: str) -> str:
    """Return the root task id recorded for a fixture run."""
    return f"task-{run_id[-16:]}"


def record(log_root: Path, run_id: str, status: str, *, created: float = 0,
           updated: float = 1, **extra: Any) -> FileRunStore:
    """Write run.json with fixed times; extra keys join the serialized record."""
    return write_run(log_root, run_id, RunStatus(status), root_task_id=root_task(run_id),
                     created_at=at(created).isoformat(), updated_at=at(updated).isoformat(),
                     **extra)


def event(store: FileRunStore, run_id: str, seq: int, kind: str, minute: float,
          detail: str = "", **refs: str) -> None:
    """Append one event with the real store."""
    store.append_event(RunEvent(seq=seq, run_id=run_id, kind=kind, at=at(minute),
                                detail=detail, refs=refs))


def started_event(store: FileRunStore, run_id: str, minute: float = 0.5,
                  request: str = NAME) -> None:
    """Append the run.started event every stored run of the kernel service begins with."""
    event(store, run_id, 0, "run.started", minute, request[:200],
          task_id=root_task(run_id), work_item_id=new_id("work"))


def host_packet(store: FileRunStore, run_id: str, interaction_id: str, operation: str,
                minute: float, **extra: Any) -> None:
    """Save a host work packet."""
    store.save_interaction(run_id, HostWorkRequest(
        id=interaction_id, work_item_id=new_id("work"), operation=operation, goal="made-up work",
        output_schema_id=schema_ids.FINDINGS, state_revision=0, created_at=at(minute), **extra))


def question(store: FileRunStore, run_id: str, interaction_id: str, minute: float,
             text: str = QUESTION_FULL) -> None:
    """Save a question for the person."""
    store.save_interaction(run_id, HumanQuestion(
        id=interaction_id, work_item_id=new_id("work"), question=text, free_text_allowed=True,
        state_revision=0, created_at=at(minute)))


def opened(store: FileRunStore, run_id: str, seq: int, interaction_id: str, minute: float,
           party: str) -> None:
    """Append interaction.opened; party is 'host' or 'human' as the kernel writes it."""
    event(store, run_id, seq, "interaction.opened", minute, party,
          work_item_id=new_id("work"), interaction_id=interaction_id)


def answer(store: FileRunStore, run_id: str, interaction_id: str, minute: float,
           *, person: bool) -> None:
    """Write the ledger entry of an accepted answer."""
    kind = ActorKind.HUMAN if person else ActorKind.HOST
    submission = InteractionSubmission(
        run_id=run_id, interaction_id=interaction_id, expected_state_revision=0,
        actor=Actor(id="user" if person else "host", kind=kind),
        response_schema_id=schema_ids.HUMAN_ANSWER if person else schema_ids.FINDINGS,
        response={"free_text": "made up"})
    store.record_submission(SubmissionRecord(
        run_id=run_id, interaction_id=interaction_id, sha256="0" * 64, submission=submission,
        accepted_at=at(minute)))


def report(log_root: Path, run_id: str, status: str, limitations: list[str],
           errors: list[dict[str, Any]] | None = None) -> None:
    """Write artifacts/report.json in the shape the finalize step writes."""
    body = {"run_id": run_id, "status": status, "work_items": [],
            "outcome": {"status": status, "limitations": limitations, "errors": errors or [],
                        "diagnostics": [], "open_questions": [], "output": None,
                        "report_ref": None}}
    FileArtifactStore(log_root).write_artifact(run_id, "report.json", json.dumps(body, indent=2))


def scramble_mtimes(run_dir: Path) -> None:
    """Give every file of a run its own file time, far from every recorded instant."""
    for index, path in enumerate(sorted(p for p in run_dir.rglob("*") if p.is_file())):
        stamp = datetime(2031, 1, 1, tzinfo=UTC).timestamp() + 3600 * index
        os.utime(path, (stamp, stamp))


def researched_run(log_root: Path, run_id: str = WAITING_RESEARCHED) -> FileRunStore:
    """Asked for research (5), received it (8), asked the person (12); rewritten later (30)."""
    store = record(log_root, run_id, "waiting_human", created=0, updated=30, name=NAME,
                   run_kind="decision")
    started_event(store, run_id)
    host_packet(store, run_id, RESEARCH_ID, "bounded_research", 5)
    opened(store, run_id, 2, RESEARCH_ID, 5, "host")
    answer(store, run_id, RESEARCH_ID, 8, person=False)
    event(store, run_id, 3, "interaction.answered", 8.1, "host", interaction_id=RESEARCH_ID)
    question(store, run_id, APPROVAL_ID, 12)
    opened(store, run_id, 5, APPROVAL_ID, 12.1, "human")
    scramble_mtimes(store.run_dir(run_id))
    return store


def agent_run(log_root: Path, run_id: str = WAITING_AGENT,
              operation: str = "synthesize_evidence", **packet: Any) -> FileRunStore:
    """A run waiting for one piece of work from the agent session."""
    store = record(log_root, run_id, "waiting_host", created=0, updated=7, name=NAME,
                   run_kind="decision")
    started_event(store, run_id)
    host_packet(store, run_id, SUMMARY_ID, operation, 6, **packet)
    opened(store, run_id, 1, SUMMARY_ID, 6, "host")
    return store


def answered_run(log_root: Path, run_id: str = ANSWERED) -> FileRunStore:
    """The person has answered (20); run.json still says waiting_human since the pause (10)."""
    store = record(log_root, run_id, "waiting_human", created=0, updated=10, name=NAME,
                   run_kind="decision")
    started_event(store, run_id)
    question(store, run_id, ANSWERED_ID, 9)
    opened(store, run_id, 1, ANSWERED_ID, 9, "human")
    answer(store, run_id, ANSWERED_ID, 20, person=True)
    return store


def stopped_run(log_root: Path, run_id: str = STOPPED) -> FileRunStore:
    """Stopped because nothing could take the request on."""
    store = record(log_root, run_id, "blocked", created=0, updated=4, name=CUT_NAME,
                   run_kind="decision", end_reason=STOP_REASON)
    started_event(store, run_id, request="x" * 300)
    event(store, run_id, 1, "work_item.blocked", 2, "no_capability")
    event(store, run_id, 2, "run.finished", 3, "blocked")
    report(log_root, run_id, "blocked", [f"no_capability: {STOP_REASON['text']}"])
    return store


def partial_run(log_root: Path, run_id: str = PARTIAL) -> FileRunStore:
    """Ended with a part only, because the same evidence would be asked for again."""
    store = record(log_root, run_id, "partial", created=0, updated=4, name=NAME,
                   run_kind="decision", end_reason=PART_REASON)
    started_event(store, run_id)
    event(store, run_id, 1, "run.finished", 3, "partial")
    report(log_root, run_id, "partial", [f"no progress: {PART_REASON['text']}"])
    return store


def unnamed_run(log_root: Path, run_id: str = UNNAMED) -> FileRunStore:
    """Recorded before names: run.json has none of the new keys."""
    store = record(log_root, run_id, "completed", created=0, updated=4)
    path = store.run_dir(run_id) / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("name", "run_kind", "end_reason"):
        data.pop(key, None)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    started_event(store, run_id, request="Decide something older.")
    event(store, run_id, 1, "run.finished", 3, "completed")
    return store


def six_runs(log_root: Path) -> None:
    """Write the six runs of DK-900e-2-iv."""
    researched_run(log_root)
    agent_run(log_root)
    answered_run(log_root)
    stopped_run(log_root)
    partial_run(log_root)
    unnamed_run(log_root)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Recorded runs for the red-first tests. (#DK-900e-2-iv)
# ====================================================================
