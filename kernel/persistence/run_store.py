"""
MODULE: kernel.persistence.run_store
GOAL: Durable, file-backed RunStorePort: run.json, the append-only event log, interaction packets
    and the submission idempotency ledger.
BUSINESS CONTEXT: The local run record is authoritative for diagnosis, cancellation and duplicate
    detection; it must survive a crash at any point and never depend on Langfuse or the graph
    checkpoint (Rev 3 sections 12.4 and 13.1).
ARCHITECTURE: Layout <run_root>/runs/<run_id>/{run.json,events.jsonl,interactions/<id>.json,
    submissions/<id>.json}. Every path segment passes safe_component. run.json is written
    atomically; events are fsynced JSONL where a repeated seq is a no-op (first write wins);
    submissions are first-write-wins (atomic create) so a replay cannot change the ledger.
    update_run and compare_and_update hold a thread lock plus an OS file lock (<run>/run.lock) so
    the compare and the write are one step even when cancel and resume run in different
    processes; the wait is bounded and a dead holder's lock is released by the OS.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel, ValidationError

from kernel.contracts.interaction import HostWorkRequest, HumanQuestion
from kernel.contracts.run import RunEvent
from kernel.persistence.base import (
    RunAlreadyExists,
    RunNotFound,
    RunRecord,
    StepRun,
    StepServed,
    StoredInteraction,
    SubmissionRecord,
    with_raised_revision,
)
from kernel.persistence.recorded_cancel import require_cancel_kept
from kernel.persistence.fsutil import (
    append_line,
    atomic_write_bytes,
    create_exclusive,
    file_lock,
    read_lines,
    read_text_or_none,
    safe_component,
)

logger = logging.getLogger(__name__)

_PACKET_TYPES: dict[str, type[HostWorkRequest] | type[HumanQuestion]] = {
    "host_work": HostWorkRequest, "human_question": HumanQuestion}


class RunStoreCorrupt(ValueError):
    """A persisted run file cannot be parsed into its record model."""

    def __init__(self, path: Path, detail: str) -> None:
        """Build the message from the file path and parse detail."""
        super().__init__(f"corrupt run store file {path}: {detail}")
        self.path = str(path)


def _read(path: Path) -> str | None:
    """Return the text of a store file, None if absent (RunStoreCorrupt if it is not UTF-8)."""
    try:
        return read_text_or_none(path)
    except UnicodeDecodeError as exc:
        raise RunStoreCorrupt(path, "the file is not UTF-8 text") from exc


def _dump(model: BaseModel) -> bytes:
    """Serialise a pydantic model to indented UTF-8 JSON bytes."""
    return (model.model_dump_json(indent=2) + "\n").encode("utf-8")


class FileRunStore:
    """RunStorePort persisting under <run_root>/runs/<run_id>/."""

    def __init__(self, run_root: Path) -> None:
        """Bind the store to run_root (created lazily)."""
        self.run_root = Path(run_root)
        self._lock = threading.RLock()

    # ---- paths -------------------------------------------------------
    def run_dir(self, run_id: str) -> Path:
        """Return the validated directory of a run."""
        return self.run_root / "runs" / safe_component(run_id)

    def _run_file(self, run_id: str) -> Path:
        """Return the path of run.json."""
        return self.run_dir(run_id) / "run.json"

    def _events_file(self, run_id: str) -> Path:
        """Return the path of events.jsonl."""
        return self.run_dir(run_id) / "events.jsonl"

    def _child(self, run_id: str, folder: str, name: str) -> Path:
        """Return <run>/<folder>/<name>.json with both segments validated."""
        return self.run_dir(run_id) / folder / f"{safe_component(name)}.json"

    @contextlib.contextmanager
    def _run_locked(self, run_id: str) -> Iterator[None]:
        """Serialise run.json writers across threads and processes (RunNotFound if absent)."""
        if not self._run_file(run_id).is_file():
            raise RunNotFound(run_id)
        with self._lock, file_lock(self.run_dir(run_id) / "run.lock"):
            yield

    # ---- run record --------------------------------------------------
    def create_run(self, record: RunRecord) -> None:
        """Create run.json exclusively (RunAlreadyExists if present)."""
        with self._lock:
            if not create_exclusive(self._run_file(record.run_id), _dump(record)):
                raise RunAlreadyExists(record.run_id)

    def get_run(self, run_id: str) -> RunRecord:
        """Return the run record (RunNotFound if absent, RunStoreCorrupt if unparseable)."""
        path = self._run_file(run_id)
        text = _read(path)
        if text is None:
            raise RunNotFound(run_id)
        try:
            return RunRecord.model_validate_json(text)
        except ValidationError as exc:
            raise RunStoreCorrupt(path, str(exc)) from exc

    def update_run(self, record: RunRecord) -> None:
        """Atomically replace run.json (RunNotFound if absent); identical content is a no-op."""
        with self._run_locked(record.run_id):
            current = self.get_run(record.run_id)
            if current == record:
                return
            atomic_write_bytes(self._run_file(record.run_id), _dump(record))

    def compare_and_update(self, record: RunRecord, expected_revision: int) -> bool:
        """Replace the record only if the stored state_revision equals expected_revision.

        Returns:
            bool: True if written with a raised state_revision, False if the stored revision
            differs (caller is stale).

        Raises:
            RunIsCancelled: If the write would not keep a recorded cancel.
        """
        with self._run_locked(record.run_id):
            replaced = self.get_run(record.run_id)
            if replaced.state_revision != expected_revision:
                return False
            require_cancel_kept(record, replaced)
            stored = with_raised_revision(record, replaced)
            atomic_write_bytes(self._run_file(record.run_id), _dump(stored))
            return True

    def list_run_dirs(self) -> list[str]:
        """Return the name of every directory under runs/, sorted."""
        runs = self.run_root / "runs"
        try:
            children = list(runs.iterdir()) if runs.is_dir() else []
        except OSError:
            logger.exception("cannot list %s", runs)
            raise
        return sorted(p.name for p in children if p.is_dir())

    def list_run_ids(self) -> list[str]:
        """Return the ids of all runs that have a run.json, sorted."""
        runs = self.run_root / "runs"
        return [name for name in self.list_run_dirs() if (runs / name / "run.json").is_file()]

    def is_cancelled(self, run_id: str) -> bool:
        """Return True if run.json carries a cancellation."""
        return self.get_run(run_id).cancel is not None

    # ---- step runs ---------------------------------------------------
    def append_step_run(self, run_id: str, step: StepRun) -> StepRun:
        """Write <run>/<node>/attempt-<n>/result.json atomically under the run lock."""
        with self._run_locked(run_id):
            found = self.read_step_runs(run_id)
            stored = step.model_copy(update={
                "seq": 1 + max((s.seq for s in found), default=0),
                "attempt": 1 + max((s.attempt for s in found if s.node_id == step.node_id),
                                   default=0)})
            atomic_write_bytes(self._step_file(run_id, stored), _dump(stored))
        return stored

    def _step_file(self, run_id: str, step: StepRun) -> Path:
        """Return <run>/<node>/attempt-<n>/result.json."""
        folder = self.run_dir(run_id) / safe_component(step.node_id)
        return folder / f"attempt-{step.attempt}" / "result.json"

    def settle_step_run(self, run_id: str, step_id: str, step: StepRun | None) -> StepRun | None:
        """Rewrite a step's result.json, or delete it for None (LookupError if unknown).

        The rewrite is atomic: when it fails, the old record stays as it was."""
        with self._run_locked(run_id):
            old = next((s for s in self.read_step_runs(run_id) if s.id == step_id), None)
            if old is None:
                msg = f"run {run_id} has no step run {step_id}"
                raise LookupError(msg)
            if step is None:
                self._step_file(run_id, old).unlink(missing_ok=True)
                return None
            stored = step.model_copy(update={"seq": old.seq, "attempt": old.attempt})
            atomic_write_bytes(self._step_file(run_id, old), _dump(stored))
        return stored

    def annotate_step_run(self, run_id: str, step_id: str, served: StepServed) -> bool:
        """Rewrite a step's result.json once with who served it (LookupError if unknown)."""
        with self._run_locked(run_id):
            step = next((s for s in self.read_step_runs(run_id) if s.id == step_id), None)
            if step is None:
                msg = f"run {run_id} has no step run {step_id}"
                raise LookupError(msg)
            if step.served is not None:
                return False
            atomic_write_bytes(
                self._step_file(run_id, step), _dump(step.model_copy(update={"served": served})))
        return True

    def read_step_runs(self, run_id: str) -> list[StepRun]:
        """Return the step runs in appended order (RunStoreCorrupt if one is unreadable)."""
        found = []
        for path in self.run_dir(run_id).glob("*/attempt-*/result.json"):
            text = _read(path)
            if text is None:
                continue
            try:
                found.append(StepRun.model_validate_json(text))
            except ValidationError as exc:
                raise RunStoreCorrupt(path, str(exc)) from exc
        return sorted(found, key=lambda s: s.seq)

    # ---- events ------------------------------------------------------
    def append_event(self, event: RunEvent) -> None:
        """Append the event; a seq that is already logged is ignored (first write wins)."""
        with self._lock:
            if any(e.seq == event.seq for e in self.read_events(event.run_id)):
                logger.debug("event seq %s already logged for %s", event.seq, event.run_id)
                return
            append_line(self._events_file(event.run_id), event.model_dump_json())

    def read_events(self, run_id: str, after_seq: int = -1) -> list[RunEvent]:
        """Return events with seq > after_seq ordered by seq; torn or bad lines are skipped."""
        events: list[RunEvent] = []
        for line in read_lines(self._events_file(run_id)):
            try:
                event = RunEvent.model_validate_json(line)
            except ValidationError:
                logger.warning("skipping unreadable event line in run %s", run_id)
                continue
            if event.seq > after_seq:
                events.append(event)
        return sorted(events, key=lambda e: e.seq)

    def read_events_strict(self, run_id: str) -> list[RunEvent]:
        """Return all events in seq order, refusing a log with a broken line.

        Only a last line that is not yet terminated is left out: it is still being written.

        Raises:
            RunStoreCorrupt: A complete line cannot be parsed.
        """
        path = self._events_file(run_id)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return []
        except OSError:
            logger.exception("read of %s failed", path)
            raise
        events = []
        for number, line in enumerate(data.split(b"\n")[:-1], start=1):
            if not line.strip():
                continue
            try:
                events.append(RunEvent.model_validate_json(line))
            except ValidationError as exc:
                raise RunStoreCorrupt(path, f"line {number} is not an event") from exc
        return sorted(events, key=lambda e: e.seq)

    def read_report(self, run_id: str) -> dict | None:
        """Return the outcome recorded in artifacts/report.json, or None if there is none."""
        path = self.run_dir(run_id) / "artifacts" / "report.json"
        try:
            text = read_text_or_none(path)
            outcome = json.loads(text)["outcome"] if text is not None else None
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("cannot read %s: %s", path, type(exc).__name__)
            return None
        return outcome if isinstance(outcome, dict) else None

    # ---- interactions ------------------------------------------------
    def save_interaction(self, run_id: str, packet: HostWorkRequest | HumanQuestion) -> None:
        """Persist the packet exactly as delivered, tagged with its type."""
        kind = "host_work" if isinstance(packet, HostWorkRequest) else "human_question"
        body = {"packet_type": kind, "packet": json.loads(packet.model_dump_json())}
        data = (json.dumps(body, indent=2) + "\n").encode("utf-8")
        with self._lock:
            atomic_write_bytes(self._child(run_id, "interactions", packet.id), data)

    def load_interaction(self, run_id: str, interaction_id: str
                         ) -> HostWorkRequest | HumanQuestion | None:
        """Return a saved packet or None."""
        path = self._child(run_id, "interactions", interaction_id)
        text = _read(path)
        if text is None:
            return None
        try:
            body = json.loads(text)
            return _PACKET_TYPES[body["packet_type"]].model_validate(body["packet"])
        except (ValueError, KeyError, TypeError) as exc:
            raise RunStoreCorrupt(path, str(exc)) from exc

    def list_interactions(self, run_id: str) -> list[StoredInteraction]:
        """Return every saved packet with whether it is answered (RunStoreCorrupt if broken)."""
        found = []
        for path in sorted((self.run_dir(run_id) / "interactions").glob("*.json")):
            packet = self.load_interaction(run_id, path.stem)
            if packet is not None:
                answered = self._child(run_id, "submissions", path.stem).is_file()
                found.append(StoredInteraction(packet, answered))
        return found

    # ---- submission ledger -------------------------------------------
    def record_submission(self, record: SubmissionRecord) -> bool:
        """Write the ledger entry unless one exists (first write wins, atomic across processes).

        Returns:
            bool: True if this call created the entry, False if one already existed.
        """
        path = self._child(record.run_id, "submissions", record.interaction_id)
        with self._lock:
            created = create_exclusive(path, _dump(record))
        if not created:
            logger.debug("submission ledger entry for %s already exists", record.interaction_id)
        return created

    def get_submission(self, run_id: str, interaction_id: str) -> SubmissionRecord | None:
        """Return the ledger entry or None."""
        path = self._child(run_id, "submissions", interaction_id)
        text = _read(path)
        if text is None:
            return None
        try:
            return SubmissionRecord.model_validate_json(text)
        except ValidationError as exc:
            raise RunStoreCorrupt(path, str(exc)) from exc


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: settle_step_run replaces or removes a step run. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: A stored step run can be told once who served it. (#DK-900c-1)
# - 2026-12-25 [python-coder]: An accepted compare_and_update raises state_revision inside the
#   locked step. (#DK-900f-2-ii)
# - 2026-12-25 [python-coder]: Step-run records, one atomic file each. (#DK-900d-1)
# - 2026-12-24 [python-coder]: Run directory listing, a strict event read and the recorded
#   outcome, so a run with a broken record is named instead of left out. (#DK-900e-2-ii)
#   (#DK-900e-2-iv)
# - 2026-12-24 [python-coder]: list_interactions for the run status. (#DK-900e-2)
# - 2026-10-02 [python-coder]: mypy: the packet type table is annotated (#KernelBootstrapV0/GROUND)
# - 2026-10-01 20:00 [python-coder]: run.json writers take an OS file lock besides the thread
#   lock, because cancel and resume are separate processes and a thread lock cannot stop one
#   overwriting the other's committed cancel. update_run is locked too so it cannot slip between
#   a compare and its write. (#KernelBootstrapV0/FIXB)
# - 2026-09-30 23:00 [python-coder]: update_run stays a plain atomic replace (the memory double
#   and P4 rely on that); optimistic concurrency is an opt-in compare_and_update so a stale
#   cancel write is never silently dropped. (#KernelBootstrapV0/P2)
# - 2026-09-30 23:00 [python-coder]: Duplicate event seq and duplicate submission are
#   first-write-wins because nodes re-execute on resume (design part 6 risk 6).
#   (#KernelBootstrapV0/P2)
# ====================================================================
