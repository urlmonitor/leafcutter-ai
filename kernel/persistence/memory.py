"""
MODULE: kernel.persistence.memory
GOAL: In-memory run, gap and artifact stores implementing the persistence ports.
BUSINESS CONTEXT: Scheduler, graph and service tests must run fast and offline without touching
    the project tree; these doubles behave like the file stores (P2) for the port contract.
ARCHITECTURE: Plain dicts and lists, no IO. Artifact names are validated exactly as the file
    store must, so tests catch path-injection mistakes early.
"""

from __future__ import annotations

import hashlib
import re

from kernel.contracts.interaction import HostWorkRequest, HumanQuestion
from kernel.contracts.run import CapabilityGap, RunEvent
from kernel.persistence.base import (
    StoredInteraction,
    ArtifactRef,
    RunAlreadyExists,
    RunNotFound,
    RunRecord,
    StepRun,
    StepServed,
    SubmissionRecord,
    aggregate_gaps,
    with_raised_revision,
)
from kernel.persistence.recorded_cancel import require_cancel_kept

ARTIFACT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class InvalidArtifactName(ValueError):
    """The artifact name is not a plain validated file name."""

    def __init__(self, name: str) -> None:
        """Build the message from the rejected name."""
        super().__init__(f"invalid artifact name: {name!r}")
        self.name = name


class MemoryRunStore:
    """RunStorePort backed by dicts."""

    def __init__(self) -> None:
        """Create an empty store."""
        self._runs: dict[str, RunRecord] = {}
        self._events: dict[str, list[RunEvent]] = {}
        self._interactions: dict[tuple[str, str], HostWorkRequest | HumanQuestion] = {}
        self._ledger: dict[tuple[str, str], SubmissionRecord] = {}
        self._steps: dict[str, list[StepRun]] = {}

    def append_step_run(self, run_id: str, step: StepRun) -> StepRun:
        """Store a step run with its attempt and position."""
        self.get_run(run_id)
        found = self._steps.setdefault(run_id, [])
        stored = step.model_copy(update={
            "seq": len(found) + 1,
            "attempt": 1 + sum(s.node_id == step.node_id for s in found)})
        found.append(stored)
        return stored

    def read_step_runs(self, run_id: str) -> list[StepRun]:
        """Return the step runs in appended order."""
        return list(self._steps.get(run_id, []))

    def settle_step_run(self, run_id: str, step_id: str, step: StepRun | None) -> StepRun | None:
        """Replace or remove a step run (LookupError if unknown)."""
        steps = self._steps.get(run_id, [])
        for index, old in enumerate(steps):
            if old.id != step_id:
                continue
            if step is None:
                del steps[index]
                return None
            steps[index] = step.model_copy(update={"seq": old.seq, "attempt": old.attempt})
            return steps[index]
        msg = f"run {run_id} has no step run {step_id}"
        raise LookupError(msg)

    def annotate_step_run(self, run_id: str, step_id: str, served: StepServed) -> bool:
        """Add who served a step unless it says so already (LookupError if unknown)."""
        steps = self._steps.get(run_id, [])
        for index, step in enumerate(steps):
            if step.id != step_id:
                continue
            if step.served is not None:
                return False
            steps[index] = step.model_copy(update={"served": served})
            return True
        msg = f"run {run_id} has no step run {step_id}"
        raise LookupError(msg)

    def list_interactions(self, run_id: str) -> list[StoredInteraction]:
        """Return every saved packet of the run with whether it is answered."""
        return [StoredInteraction(packet, key in self._ledger)
                for key, packet in sorted(self._interactions.items()) if key[0] == run_id]

    def create_run(self, record: RunRecord) -> None:
        """Create a run record."""
        if record.run_id in self._runs:
            raise RunAlreadyExists(record.run_id)
        self._runs[record.run_id] = record
        self._events.setdefault(record.run_id, [])

    def get_run(self, run_id: str) -> RunRecord:
        """Return the run record."""
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise RunNotFound(run_id) from exc

    def update_run(self, record: RunRecord) -> None:
        """Replace the run record."""
        self.get_run(record.run_id)
        self._runs[record.run_id] = record

    def compare_and_update(self, record: RunRecord, expected_revision: int) -> bool:
        """Replace the record only if the stored state_revision equals expected_revision."""
        replaced = self.get_run(record.run_id)
        if replaced.state_revision != expected_revision:
            return False
        require_cancel_kept(record, replaced)
        self._runs[record.run_id] = with_raised_revision(record, replaced)
        return True

    def list_run_ids(self) -> list[str]:
        """Return sorted run ids."""
        return sorted(self._runs)

    def list_run_dirs(self) -> list[str]:
        """Return the same ids: a memory run has no directory without a record."""
        return self.list_run_ids()

    def is_cancelled(self, run_id: str) -> bool:
        """Return True if the record carries a cancellation."""
        return self.get_run(run_id).cancel is not None

    def append_event(self, event: RunEvent) -> None:
        """Append an event."""
        self._events.setdefault(event.run_id, []).append(event)

    def read_events(self, run_id: str, after_seq: int = -1) -> list[RunEvent]:
        """Return events after after_seq ordered by seq."""
        events = [e for e in self._events.get(run_id, []) if e.seq > after_seq]
        return sorted(events, key=lambda e: e.seq)

    def save_interaction(self, run_id: str, packet: HostWorkRequest | HumanQuestion) -> None:
        """Store the packet as delivered."""
        self._interactions[(run_id, packet.id)] = packet

    def load_interaction(self, run_id: str, interaction_id: str
                         ) -> HostWorkRequest | HumanQuestion | None:
        """Return a saved packet or None."""
        return self._interactions.get((run_id, interaction_id))

    def record_submission(self, record: SubmissionRecord) -> bool:
        """Write the ledger entry unless one exists (first write wins); True if this call wrote."""
        key = (record.run_id, record.interaction_id)
        if key in self._ledger:
            return False
        self._ledger[key] = record
        return True

    def get_submission(self, run_id: str, interaction_id: str) -> SubmissionRecord | None:
        """Return the ledger entry or None."""
        return self._ledger.get((run_id, interaction_id))


class MemoryGapStore:
    """GapStorePort backed by a list of observations."""

    def __init__(self) -> None:
        """Create an empty store."""
        self.observations: list[CapabilityGap] = []
        self.drafts: dict[str, str] = {}

    def record(self, gap: CapabilityGap) -> None:
        """Append an observation; an observation id that is already stored is ignored."""
        if any(obs.id == gap.id for obs in self.observations):
            return
        self.observations.append(gap)

    def load_gaps(self) -> list[CapabilityGap]:
        """Return aggregated gaps."""
        return aggregate_gaps(self.observations)

    def write_draft(self, gap: CapabilityGap, markdown: str) -> str:
        """Store the draft and return its reference."""
        ref = f"drafts/{gap.gap_key}.md"
        self.drafts[ref] = markdown
        return ref


class MemoryArtifactStore:
    """ArtifactStorePort backed by a dict."""

    def __init__(self) -> None:
        """Create an empty store."""
        self._blobs: dict[tuple[str, str], bytes] = {}

    def write_artifact(self, run_id: str, name: str, content: bytes | str) -> ArtifactRef:
        """Store content under a validated name."""
        if not ARTIFACT_NAME_RE.fullmatch(name):
            raise InvalidArtifactName(name)
        data = content.encode("utf-8") if isinstance(content, str) else content
        self._blobs[(run_id, name)] = data
        return ArtifactRef(ref=name, sha256=hashlib.sha256(data).hexdigest(),
                           size_bytes=len(data))

    def read_artifact(self, run_id: str, ref: str) -> bytes:
        """Return stored bytes (KeyError if unknown)."""
        return self._blobs[(run_id, ref)]

    def absolute_path(self, run_id: str, ref: str) -> str | None:
        """Memory artifacts have no filesystem path."""
        return None


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: settle_step_run, as the file store does it. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: annotate_step_run, as the file store does it. (#DK-900c-1)
# - 2026-12-25 [python-coder]: compare_and_update raises state_revision by the file store's
#   rule. (#DK-900f-2-ii)
# - 2026-12-25 [python-coder]: Step-run records, as the file store keeps them. (#DK-900d-1)
# - 2026-12-24 [python-coder]: list_run_dirs for the run list. (#DK-900e-2-ii)
# - 2026-10-01 20:00 [python-coder]: record_submission reports whether it created the entry and
#   gap observations dedupe by id, so the double behaves like the file stores.
#   (#KernelBootstrapV0/FIXB)
# - 2026-09-30 22:00 [python-coder]: ARTIFACT_NAME_RE and InvalidArtifactName are exported so the
#   file store (P2) enforces the identical rule. (#KernelBootstrapV0/P1)
# ====================================================================
