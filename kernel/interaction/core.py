"""
MODULE: kernel.interaction.core
GOAL: The one place that checks an answer to a waiting run and records it exactly once, for the
    decision kernel's scheduler and for route graphs.
BUSINESS CONTEXT: A submission is the only way outside content enters a waiting run. It is checked
    against the waiting point, a person's answer must arrive through a verified person channel, and
    the first answer written to the run's ledger is the only one the run continues with.
ARCHITECTURE: Scheduler-independent (ADR-084 4.2): inputs are an explicit waiting point, the
    verified channel set by the entry point and the run-store port. It must not import the
    scheduler, the capabilities, the service or the two adapters (`submissions`, `ledger`).
    `check_answer` is pure; `admit` is the cancelled -> ledger -> check -> write sequence both
    callers share; `submit_answer` is the route graphs' entry point.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from kernel.contracts import (
    ActorKind,
    Choice,
    InteractionSubmission,
    PayloadValidationError,
    SemanticContext,
    SemanticValidationError,
    canonical_json,
    schema_ids,
    sha256_hex,
    utc_now,
    validate_payload,
    validate_semantics,
)
from kernel.contracts.payloads import HumanAnswerPayload
from kernel.persistence.base import RunStorePort, SubmissionRecord
from kernel.persistence.fsutil import UnsafePathComponent
from kernel.persistence.relay import RELAYED, Relay

logger = logging.getLogger(__name__)

#: The verified channels through which a person answers (ADR-085 3.1).
PERSON_CHANNELS = frozenset({"atlas", "terminal"})
#: Those, and the channel of a person's answer an agent session passed on (Amendment 3).
ANSWER_CHANNELS = PERSON_CHANNELS | {RELAYED}


class RejectionCode(StrEnum):
    """Stable codes a client may branch on (never renamed)."""

    STALE_REVISION = "stale_revision"
    NOT_PENDING = "not_pending"
    WRONG_KIND = "wrong_kind"
    ACTOR_MISMATCH = "actor_mismatch"
    CHANNEL_UNVERIFIED = "channel_unverified"
    SCHEMA_INVALID = "schema_invalid"
    SEMANTIC_INVALID = "semantic_invalid"
    FORGED_ID = "forged_id"
    CANCELLED_OR_SUPERSEDED = "cancelled_or_superseded"


_REQUIRED_KEYS = ("run_id", "interaction_id", "expected_state_revision", "actor",
                  "response_schema_id", "response")


@dataclass(frozen=True)
class Verdict:
    """Outcome of checking one submission: accepted (with the parsed model) or one rejection."""

    code: RejectionCode | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    submission: InteractionSubmission | None = None
    repairable: bool = False

    @property
    def ok(self) -> bool:
        """True if the submission may be applied."""
        return self.code is None


@dataclass(frozen=True)
class WaitingPoint:
    """The one thing a run waits at, as its caller knows it (the core never looks it up).

    `gate_id` is None for the kernel's decision runs, which have no gates.
    """

    interaction_id: str
    gate_id: str | None
    choices: tuple[Choice, ...] = ()
    state_revision: int = 0
    required_actor_kind: str = ActorKind.HUMAN.value
    response_schema_id: str = schema_ids.HUMAN_ANSWER
    free_text_allowed: bool = False
    structured_allowed: bool = False
    subject_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunFacts:
    """The ids a run knows: what it issued, what is dead and what an answer may cite."""

    run_id: str | None
    issued: frozenset[str] = frozenset()
    dead: frozenset[str] = frozenset()
    evidence_ids: frozenset[str] = frozenset()
    finding_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Admission:
    """What `admit` decided: a refusal, or the ledger entry that holds the answer.

    Attributes:
        verdict: Accepted, or the one refusal.
        entry: The ledger entry (None on a refusal).
        created: True if this call wrote the entry.
        raced: True if an identical entry was written by someone else during this call.
    """

    verdict: Verdict
    entry: SubmissionRecord | None = None
    created: bool = False
    raced: bool = False


@dataclass(frozen=True)
class AnswerResult:
    """What `submit_answer` did; refusals are reported here, never raised."""

    accepted: bool
    replayed: bool = False
    code: RejectionCode | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    entry: SubmissionRecord | None = None
    resume_value: dict[str, Any] | None = None


class LedgerEntryMissing(RuntimeError):
    """The run store reported a ledger entry that it then could not read."""

    def __init__(self, run_id: str, interaction_id: str) -> None:
        """Name the run and the interaction."""
        super().__init__(f"no ledger entry to read back: run {run_id}, {interaction_id}")


def reject(code: RejectionCode, message: str, *, repairable: bool = False, **details: Any
           ) -> Verdict:
    """Build a rejecting verdict (repairable: a host may resend corrected content)."""
    return Verdict(code=code, message=message, details=dict(details), repairable=repairable)


def submission_hash(submission: InteractionSubmission) -> str:
    """Return the sha256 of the canonical JSON of a parsed submission (the ledger key)."""
    return sha256_hex(canonical_json(submission.model_dump(mode="json")))


def _shape_problem(raw: object) -> str:
    """Return why the raw value is not even a submission object, or an empty string."""
    if not isinstance(raw, Mapping):
        return "a submission must be a JSON object"
    missing = [k for k in _REQUIRED_KEYS if k not in raw]
    if missing:
        return f"missing fields: {', '.join(missing)}"
    if not (isinstance(raw["run_id"], str) and isinstance(raw["interaction_id"], str)
            and isinstance(raw["response_schema_id"], str)
            and isinstance(raw["actor"], Mapping)):
        return "run_id, interaction_id, response_schema_id and actor have the wrong type"
    revision = raw["expected_state_revision"]
    if not isinstance(revision, int) or isinstance(revision, bool):
        return "expected_state_revision must be an integer"
    return ""


def _elsewhere(interaction_id: str, waiting: WaitingPoint | None, facts: RunFacts) -> Verdict:
    """Classify a submission naming something the run is not waiting at."""
    if interaction_id not in facts.issued:
        return reject(RejectionCode.FORGED_ID, "the kernel never issued this interaction id",
                      interaction_id=interaction_id)
    if interaction_id in facts.dead:
        return reject(RejectionCode.CANCELLED_OR_SUPERSEDED,
                      "the interaction was cancelled or superseded",
                      interaction_id=interaction_id)
    return reject(RejectionCode.NOT_PENDING, "the interaction is not the pending one",
                  reason="not_waiting_here", interaction_id=interaction_id,
                  pending_interaction_id=waiting.interaction_id if waiting else None)


def _route_problem(raw: Mapping[str, Any], waiting: WaitingPoint, facts: RunFacts
                   ) -> Verdict | None:
    """Check run, interaction, revision, kind and actor; return a rejection or None."""
    if raw["run_id"] != facts.run_id:
        return reject(RejectionCode.FORGED_ID, "the run id is not this run's",
                      run_id=raw["run_id"])
    if raw["interaction_id"] != waiting.interaction_id:
        return _elsewhere(raw["interaction_id"], waiting, facts)
    if raw["expected_state_revision"] != waiting.state_revision:
        return reject(RejectionCode.STALE_REVISION, "the state revision is stale",
                      expected_state_revision=raw["expected_state_revision"],
                      state_revision=waiting.state_revision)
    if raw["response_schema_id"] != waiting.response_schema_id:
        return reject(RejectionCode.WRONG_KIND, "the response schema does not fit this interaction",
                      expected_schema=waiting.response_schema_id,
                      got_schema=raw["response_schema_id"])
    actor_kind = waiting.required_actor_kind
    if raw["actor"].get("kind") != actor_kind:
        return reject(RejectionCode.ACTOR_MISMATCH,
                      f"this interaction accepts only a {actor_kind} actor",
                      expected_actor_kind=actor_kind, got_actor_kind=raw["actor"].get("kind"))
    return None


def _channel_problem(waiting: WaitingPoint, channel: str) -> Verdict | None:
    """Refuse a person's answer that no verified person channel brought and no session passed on.

    Only `channel`, set by the entry point, counts. What the submission says about itself
    (submitter, relay, a `channel` field of its own) never changes this verdict.
    """
    if waiting.required_actor_kind != ActorKind.HUMAN.value or channel in ANSWER_CHANNELS:
        return None
    return reject(RejectionCode.CHANNEL_UNVERIFIED,
                  "the answer did not arrive through a verified person channel", channel=channel)


def _answer_problem(waiting: WaitingPoint, payload: object) -> list[str]:
    """Return why a validated human answer is not one the waiting point allows."""
    if not isinstance(payload, HumanAnswerPayload):
        return []
    if payload.free_text and not waiting.free_text_allowed:
        return ["free text is not allowed for this question"]
    if payload.is_structured and not waiting.structured_allowed:
        return ["a structured answer is not allowed for this question"]
    return []


def _semantic_context(waiting: WaitingPoint, facts: RunFacts) -> SemanticContext:
    """Return the ids this run knows, plus what a human waiting point offers."""
    known: dict[str, Any] = {"known_evidence_ids": facts.evidence_ids,
                             "known_finding_ids": facts.finding_ids}
    if waiting.required_actor_kind == ActorKind.HUMAN.value:
        return SemanticContext(
            **known, offered_choice_ids=frozenset(c.id for c in waiting.choices),
            subject_ids=frozenset(waiting.subject_ids))
    return SemanticContext(**known)


def _content_problem(submission: InteractionSubmission, waiting: WaitingPoint, facts: RunFacts,
                     payload_check: Callable[[Any], list[str]] | None) -> Verdict | None:
    """Validate the response payload structurally and semantically; return a rejection or None."""
    schema = waiting.response_schema_id
    try:
        payload = validate_payload(schema, dict(submission.response))
    except PayloadValidationError as exc:
        return reject(RejectionCode.SCHEMA_INVALID, "the response does not match its schema",
                      repairable=True, schema_id=schema, detail=exc.detail[:1500])
    extra = _answer_problem(waiting, payload)
    try:
        validate_semantics(schema, payload, _semantic_context(waiting, facts))
    except SemanticValidationError as exc:
        extra = [*extra, *exc.violations]
    if payload_check is not None:
        extra.extend(payload_check(payload))
    if not extra:
        return None
    offered = {"offered_choices": [c.id for c in waiting.choices]} if waiting.choices else {}
    return reject(RejectionCode.SEMANTIC_INVALID, "; ".join(extra), repairable=True,
                  violations=extra, **offered)


def check_answer(raw: object, waiting: WaitingPoint | None, facts: RunFacts, *,
                 channel: str | None = None,
                 payload_check: Callable[[Any], list[str]] | None = None) -> Verdict:
    """Check a raw submission against the waiting point of a run.

    Args:
        raw: The submission as received (parsed JSON, never trusted).
        waiting: What the run waits at, or None if nothing is pending.
        facts: The ids the run knows.
        channel: The channel the entry point verified. None means the caller does not enforce
            person channels (the kernel adapter only).
        payload_check: Further violations of an otherwise valid payload.

    Returns:
        Verdict: Accepted with the parsed submission, or rejected with one stable code. The
            order is: shape, run, interaction, revision, kind, actor, channel, full model,
            payload schema, semantics.
    """
    problem = _shape_problem(raw)
    if problem or not isinstance(raw, Mapping):
        return reject(RejectionCode.SCHEMA_INVALID, problem or "malformed submission")
    if waiting is None:
        return _elsewhere(raw["interaction_id"], waiting, facts)
    refused = _route_problem(raw, waiting, facts)
    if refused is None and channel is not None:
        refused = _channel_problem(waiting, channel)
    if refused is not None:
        return refused
    try:
        submission = InteractionSubmission.model_validate(dict(raw))
    except ValidationError as exc:
        return reject(RejectionCode.SCHEMA_INVALID, "the submission has invalid fields",
                      detail=str(exc)[:1500])
    refused = _content_problem(submission, waiting, facts, payload_check)
    return refused if refused is not None else Verdict(submission=submission)


def _named_entry(run_store: RunStorePort, run_id: str, raw: object) -> SubmissionRecord | None:
    """Return the ledger entry for the interaction a raw submission names, if any."""
    if not isinstance(raw, Mapping) or raw.get("run_id") != run_id:
        return None
    interaction_id = raw.get("interaction_id")
    if not isinstance(interaction_id, str):
        return None
    try:
        return run_store.get_submission(run_id, interaction_id)
    except UnsafePathComponent:
        return None  # an id that cannot name a ledger file was never issued: forged, not an error


def _already_answered(entry: SubmissionRecord) -> Verdict:
    """Refuse a different second answer, naming the recorded one."""
    details: dict[str, Any] = {
        "reason": "conflicting_duplicate", "interaction_id": entry.interaction_id,
        "channel": entry.channel, "recorded_at": entry.accepted_at.isoformat()}
    if entry.submission.response_schema_id == schema_ids.HUMAN_ANSWER:
        details["recorded_answer"] = dict(entry.submission.response)
    return reject(RejectionCode.NOT_PENDING, "this interaction was already answered differently",
                  **details)


def _against_entry(entry: SubmissionRecord, raw: Mapping[str, Any]) -> Admission:
    """Settle a submission for an answered interaction: identical replay or refusal."""
    try:
        submission = InteractionSubmission.model_validate(dict(raw))
    except ValidationError as exc:
        return Admission(reject(RejectionCode.SCHEMA_INVALID, "the submission has invalid fields",
                                detail=str(exc)[:1500]))
    if submission_hash(submission) != entry.sha256:
        return Admission(_already_answered(entry))
    return Admission(Verdict(submission=submission), entry)


def _stored(run_store: RunStorePort, run_id: str, interaction_id: str) -> SubmissionRecord:
    """Read back a ledger entry that exists."""
    entry = run_store.get_submission(run_id, interaction_id)
    if entry is None:
        raise LedgerEntryMissing(run_id, interaction_id)
    return entry


def _write(run_store: RunStorePort, run_id: str, verdict: Verdict,
           submission: InteractionSubmission, channel: str | None,
           clock: Callable[[], datetime], relay: Relay | None) -> Admission:
    """Write the accepted answer; first write wins, a later different answer is refused."""
    person = channel in PERSON_CHANNELS and submission.actor.kind is ActorKind.HUMAN
    record = SubmissionRecord(
        run_id=run_id, interaction_id=submission.interaction_id,
        sha256=submission_hash(submission), submission=submission, channel=channel,
        answerer=submission.actor if person else None, accepted_at=clock(), relay=relay)
    try:
        created = run_store.record_submission(record)
    except OSError:
        logger.exception("could not write the ledger entry of %s", submission.interaction_id)
        raise
    entry = _stored(run_store, run_id, submission.interaction_id)
    if created:
        return Admission(verdict, entry, created=True)
    if entry.sha256 != record.sha256:
        return Admission(_already_answered(entry))
    return Admission(verdict, entry, raced=True)


def admit(run_store: RunStorePort, run_id: str, raw: object, check: Callable[[], Verdict], *,
          channel: str | None = None, clock: Callable[[], datetime] = utc_now,
          relay: Relay | None = None) -> Admission:
    """Decide one submission and record it if it is the first accepted answer.

    Args:
        run_store: Run store holding the run record and the submission ledger.
        run_id: The run the submission is for.
        raw: The submission as received.
        check: Runs the check against the waiting point; only called for an unanswered one.
        channel: The verified channel to record, if the caller has one.
        clock: Source of the recorded time.
        relay: Who passed the answer on and the person's words, for the channel `relayed` only.

    Returns:
        Admission: The refusal, or the ledger entry. RunNotFound propagates.
    """
    cancel = run_store.get_run(run_id).cancel
    if cancel is not None:
        return Admission(reject(RejectionCode.CANCELLED_OR_SUPERSEDED, "the run was cancelled",
                                cancelled_by=cancel.by))
    entry = _named_entry(run_store, run_id, raw)
    if entry is not None and isinstance(raw, Mapping):
        return _against_entry(entry, raw)
    verdict = check()
    if not verdict.ok or verdict.submission is None:
        return Admission(verdict)
    return _write(run_store, run_id, verdict, verdict.submission, channel, clock, relay)


def submit_answer(run_store: RunStorePort, run_id: str, raw: object, *, waiting: WaitingPoint,
                  channel: str, known_ids: Iterable[str] = (),
                  resume: Callable[[dict[str, Any]], object] | None = None,
                  clock: Callable[[], datetime] = utc_now) -> AnswerResult:
    """Check an answer to a waiting run, record it once and continue the run with it.

    Args:
        run_store: Run store holding the run record and the submission ledger.
        run_id: The waiting run.
        raw: The submission as received (parsed JSON, never trusted).
        waiting: What the run waits at.
        channel: The channel the entry point verified (atlas, terminal, host_node or session).
        known_ids: Other interaction ids and gate ids of the route, so that an answer for one of
            them is told where the run waits instead of being called forged.
        resume: Called once with the recorded answer, after the ledger write.
        clock: Source of the recorded time.

    Returns:
        AnswerResult: Accepted (`replayed` for an identical resend, which writes and resumes
            nothing) or refused with a stable code. RunNotFound propagates.
    """
    facts = RunFacts(run_id, issued=frozenset({waiting.interaction_id, *known_ids}))
    admission = admit(run_store, run_id, raw,
                      lambda: check_answer(raw, waiting, facts, channel=channel or ""),
                      channel=channel, clock=clock)
    verdict, entry = admission.verdict, admission.entry
    if entry is None:
        where = {"waiting_gate_id": waiting.gate_id,
                 "waiting_interaction_id": waiting.interaction_id}
        refused = replace(verdict, details={**verdict.details, **where})
        return AnswerResult(False, code=refused.code, message=refused.message,
                            details=refused.details)
    if not admission.created:
        return AnswerResult(True, replayed=True, entry=entry)
    value = entry.submission.model_dump(mode="json")
    if resume is not None:
        resume(value)
    return AnswerResult(True, entry=entry, resume_value=value)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: The channel `relayed`, beside the person channels. (#DK-900f-1-v)
# - 2026-12-24 12:15 [python-coder]: Check and ledger write moved here from the two adapters. (#DK-900f-5/core)
#   A None channel (kernel adapter only) skips the person-channel rule: kernel runs stay as they are
#   until the installed skill sends people to Atlas or the terminal.
# ====================================================================
