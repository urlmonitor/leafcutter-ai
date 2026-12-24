"""
MODULE: kernel.graphs.run_control
GOAL: The run command's operations: the one command table, the run list, the status of one run
    and the where-to-answer block.
BUSINESS CONTEXT: DK-900e-2. An agent session, Atlas and a terminal must receive the same runs in
    the same state, read from the runs' own records without starting a step or calling a model.
ARCHITECTURE: Reads run-store files only (never checkpoints.sqlite, never LangGraph). The run root
    comes from the install's deployed location query (ADR-069), never from the current folder.
    A failure in one run is reported for that run and never hides the others.
"""

from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path
from typing import Any

from kernel.contracts.interaction import HumanQuestion
from kernel.graphs.run_workspaces import MakerStates, describe_workspaces, first_branch
from kernel.persistence.base import RunNotFound, RunRecord
from kernel.persistence.fsutil import UnsafePathComponent
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

COMMANDS: dict[str, dict[str, Any]] = {
    "list": {"help": "List every run of this project.", "arguments": []},
    "status": {"help": "Show one run.", "arguments": ["run_id"]},
}

_STATES_FILE = Path(__file__).with_name("run_states.json")
_CLOSING_EVENT = "interaction.repair_exhausted"
_NOT_WAITING = ("completed", "cancelled")


class Refusal(Exception):
    """A command that cannot be served: a stable reason code and words for it."""

    def __init__(self, code: str, text: str) -> None:
        """Keep the code and text of the refusal."""
        super().__init__(text)
        self.code = code
        self.text = text


def atlas_can_answer(install_root: Path, run_id: str) -> bool:
    """Return whether Atlas in this install can take the answer (nothing provides that yet)."""
    return False


def where_to_answer(install_root: Path, run_id: str) -> dict[str, Any]:
    """Build the one where-to-answer block for a run that waits for a person."""
    if "answer" not in COMMANDS:
        return {"terminal": None, "atlas": None, "reason": {
            "code": "no_terminal_answer_command",
            "text": "This install has no terminal answer command."}}
    atlas = None
    if atlas_can_answer(install_root, run_id):
        atlas = {"how_to_open": f"Open the Atlas work screen and select run {run_id}."}
    return {"terminal": {"command": "leafcutter answer"}, "atlas": atlas, "reason": None}


def open_store(install_root: Path) -> FileRunStore:
    """Return the store over the project's shared run root, or refuse.

    Raises:
        Refusal: If the install's location query cannot be loaded or does not name the root.
    """
    query = install_root / "scripts" / "knowledge" / "sink_resolution.py"
    try:
        spec = importlib.util.spec_from_file_location("leafcutter_sink_resolution", query)
        if spec is None or spec.loader is None:
            raise Refusal("run_root_unresolved", f"The location query {query} cannot be loaded.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except (OSError, ImportError, SyntaxError) as exc:
        logger.warning("cannot load the location query %s: %s", query, exc)
        raise Refusal("run_root_unresolved",
                      f"The location query {query} cannot be loaded: {exc}") from exc
    values, why = module.read_absolute_values(install_root, ("operational_log_root",))
    if values is None:
        raise Refusal("run_root_unresolved",
                      f"The shared run location of this project cannot be resolved: {why}.")
    return FileRunStore(Path(values["operational_log_root"]))


def _state_of(record: RunRecord) -> str:
    """Map a stored run status onto one of the six run states."""
    table = json.loads(_STATES_FILE.read_text(encoding="utf-8"))
    return table["run_status"][record.status.value]


def _reason(record: RunRecord, state: str) -> dict[str, Any] | None:
    """Return why a run is failed, or None for every other state."""
    if state != "failed":
        return None
    failure = record.failure
    if failure is None:
        raw = record.status.value
        return {"code": raw, "text": f"The run ended with the stored status '{raw}'."}
    return {"code": failure.code,
            "text": f"Step {failure.node} failed ({failure.kind}): {failure.remedy}"}


def _failure_block(record: RunRecord) -> dict[str, Any] | None:
    """Return what status shows of the recorded failure, with the resume command if it exists."""
    failure = record.failure
    if failure is None:
        return None
    resume = None
    if failure.restartable and "resume" in COMMANDS:
        resume = f"leafcutter resume {record.run_id}"
    return {"node": failure.node, "kind": failure.kind, "code": failure.code,
            "remedy": failure.remedy, "restartable": failure.restartable,
            "resume_command": resume}


def _summary(record: RunRecord, maker: MakerStates) -> dict[str, Any]:
    """Return the fields that the list and the status share."""
    state = _state_of(record)
    workspaces = describe_workspaces(record.workspaces, maker)
    return {"run_id": record.run_id, "status": state, "reason": _reason(record, state),
            "branch": first_branch(workspaces), "workspaces": workspaces}


def _unreadable(run_id: str, exc: Exception) -> dict[str, Any]:
    """Report one run whose records cannot be read."""
    logger.warning("cannot read run %s: %s", run_id, exc)
    return {"run_id": run_id, "status": None,
            "reason": {"code": "unreadable", "text": f"The run's records cannot be read: {exc}"},
            "branch": None, "workspaces": []}


def list_runs(install_root: Path) -> dict[str, Any]:
    """Return {runs: [entry]} for every run under the shared run root.

    Raises:
        Refusal: If the run root cannot be resolved or listed.
    """
    store = open_store(install_root)
    maker = MakerStates(install_root)
    try:
        run_ids = store.list_run_ids()
    except OSError as exc:
        logger.warning("cannot list runs: %s", exc)
        raise Refusal("run_root_unreadable", f"The runs cannot be listed: {exc}") from exc
    runs = []
    for run_id in run_ids:
        try:
            runs.append(_summary(store.get_run(run_id), maker))
        except (OSError, ValueError, LookupError) as exc:
            runs.append(_unreadable(run_id, exc))
    return {"runs": runs}


def _step(path: Path) -> dict[str, Any]:
    """Read one step-run record; an unreadable one has no outcome."""
    node_id = path.parent.parent.name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"node_id": data["node_id"], "node_kind": data.get("node_kind"),
                "attempt": path.parent.name, "outcome": data["outcome"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("cannot read step record %s: %s", path, exc)
        return {"node_id": node_id, "node_kind": None, "attempt": path.parent.name,
                "outcome": None}


def _steps(run_dir: Path) -> list[dict[str, Any]]:
    """Return the step-run records of a run in the order they were written."""
    paths = sorted(run_dir.glob("*/attempt-*/result.json"),
                   key=lambda p: (p.stat().st_mtime_ns, p.as_posix()))
    return [_step(path) for path in paths]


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


def run_status(install_root: Path, run_id: str) -> dict[str, Any]:
    """Return the status object of one run.

    Raises:
        Refusal: If there is no such run or the run root cannot be resolved.
    """
    store = open_store(install_root)
    try:
        record = store.get_run(run_id)
        answer = _summary(record, MakerStates(install_root))
        pending = [] if answer["status"] in _NOT_WAITING else _pending(store, run_id)
        steps = _steps(store.run_dir(run_id))
    except (RunNotFound, UnsafePathComponent) as exc:  # an unsafe id was never issued
        raise Refusal("run_not_found", f"There is no run {run_id}.") from exc
    except (OSError, ValueError) as exc:
        return {**_unreadable(run_id, exc), "failure": None, "steps": [],
                "pending_interactions": [], "where_to_answer": None}
    waits = answer["status"] == "waiting_human" and any(
        item["addressee"] == "person" for item in pending)
    return {**answer, "failure": _failure_block(record), "steps": steps,
            "pending_interactions": pending,
            "where_to_answer": where_to_answer(install_root, run_id) if waits else None}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: One command table, run list, status and the where-to-answer
#   block, read from run-store files only. (#DK-900e-2) (#BO-4600f-3)
# ====================================================================
