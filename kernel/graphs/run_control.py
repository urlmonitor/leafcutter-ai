"""
MODULE: kernel.graphs.run_control
GOAL: The run command's operations: the one command table, the run list, the status of one run
    and the where-to-answer block. Starting a run is kernel.graphs.worker's.
BUSINESS CONTEXT: DK-900e-2. An agent session, Atlas and a terminal must receive the same runs in
    the same state, read from the runs' own records without starting a step or calling a model.
ARCHITECTURE: Reads run-store files only (never checkpoints.sqlite, never LangGraph). The run root
    comes from the install's deployed location query (ADR-069), never from the current folder.
    A failure in one run is reported for that run and never hides the others. A decision run is
    read through kernel.graphs.run_facts and run_history; other runs show the stored record.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

from kernel.contracts.enums import RunStatus
from kernel.contracts.interaction import HumanQuestion
from kernel.graphs import run_facts
from kernel.graphs.record_fields import DECISION, tables
from kernel.graphs.resuming import liveness
from kernel.graphs.run_history import history
from kernel.graphs.run_list import priority, view
from kernel.graphs.run_workspaces import MakerStates, describe_workspaces, first_branch
from kernel.persistence.base import RunRecord
from kernel.persistence.fsutil import read_text_or_none
from kernel.persistence.run_store import FileRunStore
from kernel.persistence.step_run import CALL_STARTED

logger = logging.getLogger(__name__)

_QUERY_TIMEOUT_SECONDS = 60

COMMANDS: dict[str, dict[str, Any]] = {
    "list": {"help": "List every run of this project.", "arguments": []},
    "status": {"help": "Show one run.", "arguments": ["run_id"]},
    "wait": {"help": "Wait until a run needs someone or stops.", "arguments": ["run_id"]},
    "result": {"help": "Show a run's outcome and steps.", "arguments": ["run_id"]},
    "resume": {"help": "Continue a stopped run from its last saved step.",
               "arguments": ["run_id"]},
    "run": {"help": "Start a run in its own process.", "arguments": [
        "<route>", "[<subject-id>...]", "[--request FILE]", "[--workspace DIR]",
        "[--started-via atlas]"]},
    "answer": {"help": "Answer a waiting run at your terminal.", "arguments": []},
    "submit": {"help": "Submit a proven answer (JSON on stdin).", "arguments": [
        "<run-id>", "<interaction-id>", "<state-revision>", "[--channel atlas|terminal]",
        "[--proof HEX]"]},
    "cancel": {"help": "Cancel a waiting run.", "arguments": [
        "<run-id>", "[--channel atlas|terminal]", "[--proof HEX]"]},
}

# Set by the host CLI in the processes it starts. CLAUDECODE: code.claude.com/docs/en/env-vars.
# CODEX_THREAD_ID: openai/codex, codex-rs/protocol/src/shell_environment.rs.
HOST_CLI_MARKERS = ("CLAUDECODE", "CODEX_THREAD_ID")
ATLAS_START_ARGUMENTS = ("--started-via", "atlas")
# Run ids of routes (gr-), of workflow runs (wf_) and of decision runs (run-); use fullmatch.
RUN_ID_PATTERN = r"gr-[a-z]+(?:-[a-z]+)*-[0-9]+|wf_[0-9a-f]+-[0-9]+|run-[0-9a-f]+"

_CLOSING_EVENT = "interaction.repair_exhausted"
_NOT_WAITING = ("completed", "cancelled")


class Refusal(Exception):
    """A command that cannot be served: a stable reason code and words for it."""

    def __init__(self, code: str, text: str, **details: Any) -> None:
        """Keep the code and text of the refusal and what else its reason names."""
        super().__init__(text)
        self.code = code
        self.text = text
        self.details = details


def atlas_can_answer(install_root: Path, run_id: str) -> bool:
    """Return whether Atlas in this install can take the answer (nothing provides that yet)."""
    return False


def where_to_answer(
    install_root: Path, run_id: str, *, decision: bool = False
) -> dict[str, Any]:
    """Build the one where-to-answer block for a run that waits for a person.

    A decision run names no place: `answer` cannot take its answer yet (DK-1000c-1).
    """
    if "answer" not in COMMANDS or decision:
        return {"terminal": None, "atlas": None, "reason": {
            "code": "no_terminal_answer_command",
            "text": "This install has no terminal answer command."}}
    atlas = None
    if atlas_can_answer(install_root, run_id):
        atlas = {"how_to_open": f"Open the Atlas work screen and select run {run_id}."}
    return {"terminal": {"command": "leafcutter answer"}, "atlas": atlas, "reason": None}


def _declared_run_root(install_root: Path) -> Path:
    """Ask the install's deployed location query, as its own process, for the shared run root."""
    query = install_root / "scripts" / "knowledge" / "sink_resolution.py"
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(query), "--print-location", "root"],
            capture_output=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=_QUERY_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("cannot ask the location query %s: %s", query, exc)
        text = f"The location query {query} could not be asked: {exc}"
        raise Refusal("run_root_unresolved", text) from exc
    declared = done.stdout.strip()
    if done.returncode != 0 or not declared:
        logger.warning("the location query %s refused: %s", query, done.stderr.strip())
        text = f"The shared run location of this project cannot be resolved: {done.stderr.strip()}"
        raise Refusal("run_root_unresolved", text)
    return Path(declared)


def open_store(install_root: Path) -> FileRunStore:
    """Return the store over the project's shared run root, or refuse.

    Raises:
        Refusal: If the install's location query cannot be asked or does not name the root.
    """
    return FileRunStore(_declared_run_root(install_root))


def _state_of(record: RunRecord) -> str:
    """Map a stored run status onto one of the six run states."""
    return tables()["run_status"][record.status.value]


def _reason(record: RunRecord, state: str) -> dict[str, Any] | None:
    """Return why a run is failed, or else how it says it ended, if it says so."""
    if state != "failed":
        return record.end_reason.model_dump(include={"code", "text"}) if record.end_reason else None
    failure = record.failure
    if failure is None:
        raw = record.status.value
        return {"code": raw, "text": f"The run ended with the stored status '{raw}'."}
    return {"code": failure.code,
            "text": f"Step {failure.node} failed ({failure.kind}): {failure.remedy}"}


def _resume_command(store: FileRunStore, record: RunRecord, *, dead: bool = False) -> str | None:
    """Return the command that continues a restartable failed run or a dead one, if the table
    holds one and the run has what a continue needs."""
    failed = record.status is not RunStatus.RUNNING and record.failure is not None \
        and record.failure.restartable
    if not (failed or dead) or "resume" not in COMMANDS \
            or not liveness.continuable(store, record):
        return None
    return f"leafcutter resume {record.run_id}"


def failure_block(store: FileRunStore, record: RunRecord) -> dict[str, Any] | None:
    """Return the open failure as `wait` and `result` show it: what `status` shows of it,
    with the resume command inside."""
    block = view.failure_block(record)
    if block is None:
        return None
    return {**block, "resume_command": _resume_command(store, record)}


def _last_change(record: RunRecord) -> dict[str, Any] | None:
    """Return the recorded last status change, or None while it is unknown."""
    change = record.last_status_change
    if change is None:
        return None
    return {"by": change.by, "channel": change.channel, "at": run_facts.iso(change.at),
            "why": change.why}


def _entry(run_id: str, **fields: Any) -> dict[str, Any]:
    """Return a list entry with every field present."""
    entry: dict[str, Any] = {
        "run_id": run_id, "name": run_id, "run_kind": None, "status": None,
        "waiting_for": None, "waiting_on": None, "started_at": None, "last_change_at": None,
        "reason": None, "markers": [], "branch": None, "workspaces": [],
        "progress": None, "failure": None, "failed_leaf_count": None, "process_alive": None,
        "watch": None}
    entry.update(fields)
    return entry


def _summary(store: FileRunStore, facts: run_facts.RunFacts,
             maker: MakerStates) -> dict[str, Any]:
    """Return the fields that the list and the status share."""
    record = facts.record
    workspaces = describe_workspaces(record.workspaces, maker)
    fields: dict[str, Any] = {
        "name": record.name or record.run_id, "run_kind": record.run_kind,
        "started_at": run_facts.iso(record.created_at),
        "branch": record.branch or first_branch(workspaces), "workspaces": workspaces,
        "failure": view.failure_flag(record)}
    if not facts.is_decision:
        state = _state_of(record)
        fields.update(view.route_fields(record, state),
                      process_alive=liveness.alive(store, record))
        return _entry(record.run_id, **fields, status=state, reason=_reason(record, state),
                      last_change_at=run_facts.iso(record.updated_at))
    stand = run_facts.standing(facts)
    block = run_facts.waiting_on(stand.awaited) if stand.awaited else None
    fields.update(
        run_kind=DECISION, status=stand.status, waiting_on=block,
        waiting_for=run_facts.waiting_line(block) if block else None,
        last_change_at=run_facts.iso(stand.changed_at),
        reason=run_facts.failed_reason(store, facts) if stand.status == "failed" else None)
    return _entry(record.run_id, **fields)


def _unreadable(store: FileRunStore, run_id: str, exc: Exception) -> dict[str, Any]:
    """Report one run whose records cannot be read, naming the file below the run root.

    Only the error's type is logged: a parse error repeats the text of the file.
    """
    broken = getattr(exc, "path", None) or getattr(exc, "filename", None)
    name = f"runs/{run_id}/run.json"
    if broken:
        path = Path(broken)
        inside = path.is_relative_to(store.run_root)
        name = path.relative_to(store.run_root).as_posix() if inside else path.name
    logger.warning("cannot read run %s: %s in %s", run_id, type(exc).__name__, name)
    reason = {"code": "unreadable", "text": f"The run's records cannot be read: {name}"}
    return _entry(run_id, reason=reason, markers=["unreadable"])


def _watch(store: FileRunStore, record: RunRecord, install_root: Path,
           started: list[str]) -> dict[str, Any] | None:
    """Return the watch block of a run, starting an interrupted watching again (DK-900e-1-iv)."""
    from kernel.graphs.pr_watch import block  # noqa: PLC0415 - it imports this module

    return block.watch_block(store.run_dir(record.run_id), record, install_root, started)


def list_runs(install_root: Path) -> dict[str, Any]:
    """Return {runs: [entry]} for every run directory under the shared run root, in order.

    Raises:
        Refusal: If the run root cannot be resolved or listed.
    """
    store = open_store(install_root)
    maker = MakerStates(install_root)
    runs = []
    started: list[str] = []  # the watchings this request starts, which are limited
    for run_id in _run_dirs(store):
        try:
            facts = run_facts.load(store, run_id)
            entry = _summary(store, facts, maker)
            entry["watch"] = _watch(store, facts.record, install_root, started)
            runs.append(priority.Listed(entry, facts.record, facts.is_decision))
        except (OSError, ValueError, LookupError) as exc:
            runs.append(priority.Listed(_unreadable(store, run_id, exc)))
    return {"runs": priority.arranged(Path(install_root).resolve().parent, runs)}


def _run_dirs(store: FileRunStore) -> list[str]:
    """Return every run directory name, or refuse."""
    try:
        return store.list_run_dirs()
    except OSError as exc:
        logger.warning("cannot list runs: %s", exc)
        raise Refusal("run_root_unreadable", f"The runs cannot be listed: {exc}") from exc


def _step(path: Path) -> dict[str, Any] | None:
    """Read one step-run record; an unreadable one has no outcome, a removed one is None."""
    node_id = path.parent.parent.name
    try:
        text = read_text_or_none(path)
        if text is None:
            return None
        data = json.loads(text)
        return {"node_id": data["node_id"], "node_kind": data.get("node_kind"),
                "attempt": path.parent.name, "outcome": data["outcome"],
                "seq": data.get("seq", 0)}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("cannot read step record %s: %s", path, exc)
        return {"node_id": node_id, "node_kind": None, "attempt": path.parent.name,
                "outcome": None}


def recorded_steps(run_dir: Path) -> list[dict[str, Any]]:
    """Return the step-run records of a run in the order they were written."""
    paths = sorted(run_dir.glob("*/attempt-*/result.json"),
                   key=lambda p: (p.stat().st_mtime_ns, p.as_posix()))
    found = [step for path in paths if (step := _step(path)) is not None]
    steps = sorted(found, key=lambda step: step.get("seq", 0))
    return [{key: value for key, value in step.items() if key != "seq"} for step in steps
            if step["outcome"] != CALL_STARTED]  # a launched call without a result is no step


def _pending(store: FileRunStore, run_id: str) -> list[dict[str, Any]]:
    """Return the interactions of a run that still wait for an answer."""
    closed = {event.refs.get("interaction_id") for event in store.read_events(run_id)
              if event.kind == _CLOSING_EVENT}
    pending = []
    for packet, answered in store.list_interactions(run_id):
        if answered or packet.id in closed:
            continue
        if isinstance(packet, HumanQuestion):
            addressee, text = "person", packet.question
            choices = [c.model_dump(mode="json") for c in packet.choices]
        else:
            addressee, text, choices = "host", packet.goal, []
        pending.append({"interaction_id": packet.id, "addressee": addressee, "text": text,
                        "choices": choices, "state_revision": packet.state_revision})
    return pending


def _decision_detail(facts: run_facts.RunFacts) -> dict[str, Any]:
    """Return what only the status of a decision run adds: its one pending item and history."""
    stand = run_facts.standing(facts)
    pending = [run_facts.pending_item(stand.awaited)] if stand.awaited else []
    return {"steps": None, "step_list": None, "current_step_id": None,
            "pending_interactions": pending,
            "history": history(facts, stand)}


def open_run_store(install_root: Path, run_id: str) -> FileRunStore:
    """Return the store holding one run.

    Raises:
        Refusal: If there is no such run or the run root cannot be resolved.
    """
    store = open_store(install_root)
    if run_id not in _run_dirs(store):  # also refuses an id that was never issued
        raise Refusal("run_not_found", f"There is no run {run_id}.")
    return store


def run_status(install_root: Path, run_id: str) -> dict[str, Any]:
    """Return the status object of one run.

    Raises:
        Refusal: If there is no such run or the run root cannot be resolved.
    """
    store = open_run_store(install_root, run_id)
    try:
        facts = run_facts.load(store, run_id)
        answer = _summary(store, facts, MakerStates(install_root))
        if facts.is_decision:
            detail = _decision_detail(facts)
        else:
            pending = [] if answer["status"] in _NOT_WAITING else _pending(store, run_id)
            detail = {"steps": recorded_steps(store.run_dir(run_id)),
                      "pending_interactions": pending}
            detail.update(view.detail(facts.record, answer["status"]))
    except (OSError, ValueError, LookupError) as exc:
        return {**_unreadable(store, run_id, exc), "failure": None, "steps": [],
                "current_step_id": None, "step_list": None, "resume_command": None,
                "pending_interactions": [], "where_to_answer": None, "history": None,
                "last_status_change": None, "can_continue": None}
    waits = answer["status"] == "waiting_human" and any(
        item.get("addressee", item.get("party")) == "person"
        for item in detail["pending_interactions"])
    dead = answer["process_alive"] is False
    command = _resume_command(store, facts.record, dead=dead)
    return {**answer, **detail, "failure": view.failure_block(facts.record),
            "watch": _watch(store, facts.record, install_root, []),
            "resume_command": command, "can_continue": command is not None,
            "last_status_change": _last_change(facts.record),
            "where_to_answer": where_to_answer(
                install_root, run_id, decision=facts.is_decision) if waits else None}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: A run that waits for its pull request shows its watching, which
#   list and status start again. (#DK-900e-1-iii) (#DK-900e-1-iv)
# - 2026-12-26 [python-coder]: No resume_command for a run that resume refuses. (#DK-900f-2)
# - 2026-12-26 [python-coder]: resume, process_alive and can_continue. (#DK-900f-2)
# - 2026-12-26 [python-coder]: A launched call without a result is not listed as a step.
#   (#DK-900c-1-i)
# - 2026-12-25 [python-coder]: Name, progress, waiting line, priority and order in the list;
#   status gives the whole recorded failure, with resume_command beside it. (#BO-4600f-1)
#   (#BO-4600f-2)
# - 2026-12-25 [python-coder]: The `wait` and `result` entries; failure block, step records and
#   the one-run store shared with kernel.graphs.following. (#DK-900e-3) (#DK-900e-5)
# - 2026-12-24 [python-coder]: The location query is asked as a process; no kernel module loads
#   code dynamically. (#DK-900e-2)
# - 2026-12-27 [python-coder]: The run's own branch stands before a workspace's. (#BO-4600f-3)
# - 2026-12-25 [python-coder]: answer, submit and cancel entries; a decision run names no
#   answer place. (#DK-900f-1)
# - 2026-12-25 [python-coder]: The `run` entry, the host-CLI markers, the Atlas arguments and
#   the run-id pattern. (#DK-900e-1)
# - 2026-12-24 [python-coder]: status gives the recorded last status change. (#BO-4600g-2)
# - 2026-12-24 [python-coder]: Decision runs give name, waiting party, times, reason and
#   history; every run directory is listed, a broken one as unreadable. (#DK-900e-2-iv)
#   (#DK-900e-2-ii)
# - 2026-12-24 [python-coder]: One command table, run list, status and the where-to-answer
#   block, read from run-store files only. (#DK-900e-2) (#BO-4600f-3)
# ====================================================================
