"""
MODULE: kernel.persistence.base
GOAL: Storage ports (run, gap, artifact stores), their record models and the shared gap
    aggregation.
BUSINESS CONTEXT: Runs must survive process restarts, duplicate submissions must be idempotent
    and gap telemetry must feed the capability backlog (Rev 3 sections 12.4, 13.1, 14). Ports let
    the scheduler run against memory in tests and against files in production (P2).
ARCHITECTURE: Ports are synchronous Protocols (writes are small atomic file operations). The
    file-backed implementations (P2) and memory doubles (memory.py) share aggregate_gaps so the
    observation-to-gap rules are defined once.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, NamedTuple, Protocol, runtime_checkable

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from kernel.contracts.base import KernelModel, utc_now
from kernel.contracts.enums import RunStatus
from kernel.contracts.interaction import HostWorkRequest, HumanQuestion, InteractionSubmission
from kernel.contracts.run import MAX_EXAMPLE_RUNS, CapabilityGap, RunEvent
from kernel.contracts.task import Actor
from kernel.observability.tracer import TraceState
from kernel.persistence.relay import Relay, require_matching
from kernel.persistence.run_view_fields import VIEW_FIELDS, RunViewFields
from kernel.persistence.step_run import StepRun, StepServed


class RunNotFound(LookupError):
    """No run record exists for the run id."""

    def __init__(self, run_id: str) -> None:
        """Build the message from the run id."""
        super().__init__(f"run not found: {run_id}")
        self.run_id = run_id


class RunAlreadyExists(ValueError):
    """A run record with this id already exists."""

    def __init__(self, run_id: str) -> None:
        """Build the message from the run id."""
        super().__init__(f"run already exists: {run_id}")
        self.run_id = run_id


class RunRecordContended(RuntimeError):
    """The run record kept changing while something was being written to it."""

    def __init__(self, run_id: str) -> None:
        """Build the message from the run id."""
        super().__init__(f"run {run_id} changed while its record was being written")


class CancelInfo(KernelModel):
    """Who cancelled a run, when and through which person channel."""

    by: str
    at: datetime
    channel: Literal["atlas", "terminal"] | None = None
    """None for a cancel recorded before channels, or by a kernel run."""

    @model_serializer(mode="wrap")
    def _omit_channel(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave an unknown channel out, so older readers accept the record."""
        data = handler(self)
        if data.get("channel") is None:
            data.pop("channel", None)
        return data


class RecordedWorkspace(BaseModel):
    """A workspace a run got, as the workspace maker named it then."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str
    slug: str
    branch: str | None
    path: str


class EndReason(BaseModel):
    """Why a failed run ended: a code (None when nothing was recorded) and words for it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str | None
    text: str


Channel = Literal["atlas", "terminal"]
StartChannel = Literal["session", "atlas", "terminal"]


class StatusChange(BaseModel):
    """Who or what changed a run's state last, through which channel, when and why."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    by: Literal["person", "session", "runner"]
    """`session`: an agent session passed the person's answer on."""
    channel: Channel | Literal["relayed"] | None
    at: datetime
    why: str


class NodeFailure(KernelModel):
    """The typed record of a failed step (ADR-084 Amendment 1 section 9.2)."""

    node: str
    kind: str
    code: str
    attempt: int
    input_fingerprint: str
    handling: str
    restartable: bool
    remedy: str
    artifact_paths: list[str] = Field(default_factory=list)
    step_answer: str | None = None
    provider: str | None = None
    allowance_tokens: int | None = None
    measured_tokens: int | None = None

    @model_serializer(mode="wrap")
    def _omit_unmeasured(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the sizes out of a failure that measured none, so older readers accept it."""
        data = handler(self)
        for name in ("allowance_tokens", "measured_tokens"):
            if data.get(name) is None:
                data.pop(name, None)
        return data


class RunRecord(RunViewFields):
    """Contents of run.json: the authoritative small record of a run."""

    run_id: str
    root_task_id: str
    status: RunStatus = RunStatus.RUNNING
    state_revision: int = Field(default=0, ge=0)
    trace: TraceState | None = None
    cancel: CancelInfo | None = None
    registry_hash: str | None = None
    workspaces: list[RecordedWorkspace] | None = None
    failure: NodeFailure | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    name: str | None = None
    run_kind: str | None = None
    end_reason: EndReason | None = None
    last_status_change: StatusChange | None = None
    route: str | None = None
    subject_ids: list[str] | None = None
    started_at: datetime | None = None
    started_via: StartChannel | None = None
    """What the caller's environment and arguments said; it proves nothing about who called."""
    branch: str | None = None
    """The branch a run without a recorded workspace works on."""

    @model_serializer(mode="wrap")
    def _omit_unstarted(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave the start fields out of a run no `run` command started, for older readers."""
        data = handler(self)
        for name in ("route", "subject_ids", "started_at", "started_via", "branch", *VIEW_FIELDS):
            if data.get(name) is None:
                data.pop(name, None)
        return data


def with_raised_revision(given: RunRecord, replaced: RunRecord) -> RunRecord:
    """Return what an accepted compare_and_update stores, the same rule in every run store.

    Its state_revision is the larger of the given one and the replaced one plus one, so it
    rises with every accepted change, also for a writer that passes the number it read.
    """
    revision = max(given.state_revision, replaced.state_revision + 1)
    return given.model_copy(update={"state_revision": revision})


class SubmissionRecord(KernelModel):
    """Idempotency ledger entry for an accepted submission."""

    run_id: str
    interaction_id: str
    sha256: str
    submission: InteractionSubmission
    accepted_at: datetime = Field(default_factory=utc_now)
    channel: str | None = None
    """Channel the entry point verified; None for kernel runs and entries written before."""
    answerer: Actor | None = None
    """The person who answered, set only for the atlas and terminal channels."""
    relay: Relay | None = None
    """Who passed the answer on and the person's words; set only for the channel `relayed`."""

    @model_validator(mode="after")
    def _not_mixed_up(self) -> SubmissionRecord:
        """Keep a passed-on answer from reading as a person's own, and the other way round."""
        require_matching(self.channel, self.relay, verified=self.answerer is not None)
        return self

    @model_serializer(mode="wrap")
    def _omit_relay(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave an absent relay block out, so older readers accept the entry."""
        data = handler(self)
        if data.get("relay") is None:
            data.pop("relay", None)
        return data


class StoredInteraction(NamedTuple):
    """One saved interaction packet and whether a ledger entry answers it."""

    packet: HostWorkRequest | HumanQuestion
    answered: bool


class ArtifactRef(KernelModel):
    """Reference to a stored artifact."""

    ref: str
    sha256: str
    size_bytes: int = Field(ge=0)
    path: str | None = None


@runtime_checkable
class RunStorePort(Protocol):
    """Run records, event log, interaction packets and the submission ledger."""

    def create_run(self, record: RunRecord) -> None:
        """Create a run record (RunAlreadyExists if present)."""

    def get_run(self, run_id: str) -> RunRecord:
        """Return the run record (RunNotFound if absent)."""

    def update_run(self, record: RunRecord) -> None:
        """Atomically replace the run record (RunNotFound if absent)."""

    def compare_and_update(self, record: RunRecord, expected_revision: int) -> bool:
        """Replace the record only if the stored state_revision equals `expected_revision`.

        True: stored, with a state_revision above the replaced one (with_raised_revision).
        False (nothing written): the stored revision differs, so the caller is stale.
        RunIsCancelled (nothing written): a recorded cancel would not stay (recorded_cancel)."""

    def list_run_ids(self) -> list[str]:
        """Return all run ids, sorted."""

    def list_run_dirs(self) -> list[str]:
        """Return every run directory name, with or without a readable record, sorted."""

    def is_cancelled(self, run_id: str) -> bool:
        """Return True if the run record carries a cancellation."""

    def append_step_run(self, run_id: str, step: StepRun) -> StepRun:
        """Store a step run; return it with its attempt and position (RunNotFound if no run)."""

    def annotate_step_run(self, run_id: str, step_id: str, served: StepServed) -> bool:
        """Add who served a stored step; False if it says so already (first write wins).

        LookupError if the run has no such step run."""

    def settle_step_run(self, run_id: str, step_id: str, step: StepRun | None) -> StepRun | None:
        """Replace a step run of the same node, keeping its attempt and position; None removes it.

        LookupError if the run has no such step run."""

    def read_step_runs(self, run_id: str) -> list[StepRun]:
        """Return the step runs in the order they were appended (none for an older run)."""

    def append_event(self, event: RunEvent) -> None:
        """Append an event to the run's log."""

    def read_events(self, run_id: str, after_seq: int = -1) -> list[RunEvent]:
        """Return events with seq greater than after_seq, in seq order."""

    def save_interaction(self, run_id: str, packet: HostWorkRequest | HumanQuestion) -> None:
        """Persist the packet exactly as delivered to the host."""

    def load_interaction(self, run_id: str, interaction_id: str
                         ) -> HostWorkRequest | HumanQuestion | None:
        """Return a saved packet or None."""

    def list_interactions(self, run_id: str) -> list[StoredInteraction]:
        """Return every saved packet of the run, each with whether a ledger entry exists."""

    def record_submission(self, record: SubmissionRecord) -> bool:
        """Write the ledger entry for an accepted submission unless one exists.

        Returns True when this call created the entry and False when an earlier entry (first
        write wins, atomic across processes) was kept; the caller must then compare hashes.
        """

    def get_submission(self, run_id: str, interaction_id: str) -> SubmissionRecord | None:
        """Return the ledger entry or None."""


@runtime_checkable
class GapStorePort(Protocol):
    """Append-only gap observations with aggregated reads."""

    def record(self, gap: CapabilityGap) -> None:
        """Append one observation."""

    def load_gaps(self) -> list[CapabilityGap]:
        """Return aggregated gaps (see aggregate_gaps), sorted by gap_key."""

    def write_draft(self, gap: CapabilityGap, markdown: str) -> str:
        """Store a backlog-ready draft for the gap and return its reference."""


@runtime_checkable
class ArtifactStorePort(Protocol):
    """Run-scoped artifact storage; names are validated, host input never names a path."""

    def write_artifact(self, run_id: str, name: str, content: bytes | str) -> ArtifactRef:
        """Store content under a validated name and return its reference."""

    def read_artifact(self, run_id: str, ref: str) -> bytes:
        """Return the stored bytes (KeyError if the ref is unknown)."""

    def absolute_path(self, run_id: str, ref: str) -> str | None:
        """Return an absolute filesystem path for the client, or None for memory stores."""


def aggregate_gaps(observations: list[CapabilityGap]) -> list[CapabilityGap]:
    """Merge observations by gap_key into one gap each.

    occurrence_count sums, created_at/first_seen/last_seen take the min/min/max (so the aggregate
    never claims a later first sighting than its earliest observation), example_run_ids keeps at most
    five distinct run ids in first-seen order, `goal` and `need_title` stay those of the first
    observation (a stable readable title per gap key), and the newest observation supplies the
    rest.

    Args:
        observations: Raw gap observations.

    Returns:
        list[CapabilityGap]: Aggregated gaps sorted by gap_key.
    """
    grouped: dict[str, list[CapabilityGap]] = {}
    for obs in observations:
        grouped.setdefault(obs.gap_key, []).append(obs)
    merged: list[CapabilityGap] = []
    for key in sorted(grouped):
        group = sorted(grouped[key], key=lambda g: (g.last_seen or g.created_at, g.id))
        newest = group[-1]
        examples: list[str] = []
        for obs in group:
            for run_id in obs.example_run_ids:
                if run_id not in examples and len(examples) < MAX_EXAMPLE_RUNS:
                    examples.append(run_id)
        urls = list(dict.fromkeys(u for obs in group for u in obs.example_trace_urls))
        firsts = [g.first_seen for g in group if g.first_seen]
        lasts = [g.last_seen for g in group if g.last_seen]
        oldest = group[0]
        merged.append(newest.model_copy(update={
            "goal": oldest.goal, "need_title": oldest.need_title or newest.need_title,
            "occurrence_count": sum(g.occurrence_count for g in group),
            "created_at": min(g.created_at for g in group),
            "example_run_ids": examples, "example_trace_urls": urls[:MAX_EXAMPLE_RUNS],
            "first_seen": min(firsts) if firsts else None,
            "last_seen": max(lasts) if lasts else None,
        }))
    return merged


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: settle_step_run replaces or removes a step run. (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: StepRun lives in step_run.py; the port can add who served a
#   stored step. (#DK-900c-1)
# - 2026-12-25 [python-coder]: The store raises state_revision on every accepted
#   compare_and_update; writers did not, so two of them overwrote each other. (#DK-900f-2-ii)
# - 2026-12-25 [python-coder]: A cancel records its channel. (#DK-900f-1-iv)
# - 2026-12-25 [python-coder]: A started run records its route, subjects, start time and
#   starting channel. (#DK-900e-1)
# - 2026-12-25 [python-coder]: Step-run records of route graphs. (#DK-900d-1)
# - 2026-12-24 23:00 [python-coder]: A failure may carry the allowance and measured size;
#   RunRecordContended moved here from the graph runtime. (#DK-900b-2-i)
# - 2026-12-24 [python-coder]: The record holds its last status change, so it is written in the
#   same update as the state. (#BO-4600g-2)
# - 2026-12-24 [python-coder]: A run records its name, run kind and end reason; the port lists
#   every run directory. (#DK-900e-2-iv) (#DK-900e-2-ii)
# - 2026-12-24 [python-coder]: Recorded workspaces, the typed node failure and
#   list_interactions. (#DK-900e-2) (#BO-4600f-3)
# - 2026-12-24 12:15 [python-coder]: Ledger entries record channel and answerer. (#DK-900f-5/core)
# - 2026-10-02 [python-coder]: Aggregated gaps keep up to five distinct trace URLs.
#   (#KernelBootstrapV0/GROUND)
# - 2026-10-01 23:00 [python-coder]: A merged gap keeps the first-seen goal and need_title: the
#   key aggregates different goals of one need, and the title used to jump to whichever run came
#   last. (#KernelBootstrapV0/GROUND)
# - 2026-10-01 22:00 [python-coder]: The aggregate's created_at is the earliest observation's, not
#   the newest one's, so the envelope and the store agree on when a gap was first seen.
#   (#KernelBootstrapV0/INTENT)
# - 2026-09-30 22:00 [python-coder]: Ports are synchronous; RunNotFound lives here and is
#   re-exported by service.py so persistence never imports the service layer.
#   (#KernelBootstrapV0/P1)
# - 2026-12-25 [python-coder]: RunRecord carries the run list's fields. (#BO-4600f-1)
# - 2026-12-30 [python-coder]: A ledger entry may hold who passed the answer on.
#   (#DK-900f-1-v)
# ====================================================================
