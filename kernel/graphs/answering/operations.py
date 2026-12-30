"""
MODULE: kernel.graphs.answering.operations
GOAL: The one answer operation and the one cancel operation, for every way in alike.
BUSINESS CONTEXT: DK-900f-1 and -i, -iii, -iv, -v / ADR-085 section 3. Only a proof made with
    the install's key makes a person channel. The first recorded answer wins; a refusal changes
    nothing in the run except the note of a refused channel.
ARCHITECTURE: Answers are checked and recorded by kernel.interaction.core alone. A per-run
    answer.lock makes record-and-continue and cancel one step each. Decision runs are refused
    before anything is touched. A cancel is taken only from a run that waits: a running route
    has no point yet at which its worker would see the cancel before its next step.
"""

from __future__ import annotations

import getpass
import logging
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from kernel.contracts import ActorKind, schema_ids
from kernel.contracts.enums import RunStatus
from kernel.contracts.run import RunEvent
from kernel.graphs import run_facts, worker
from kernel.graphs.answering.continuation import RouteCannotContinue, answer_entry
from kernel.graphs.answering.waiting import newest_question, open_questions
from kernel.graphs.resuming import launch, liveness
from kernel.graphs.routes import Route
from kernel.graphs.run_list import sign_off
from kernel.graphs.run_control import HOST_CLI_MARKERS, Refusal
from kernel.interaction import channel_proof, os_user
from kernel.interaction.core import (
    PERSON_CHANNELS,
    RejectionCode,
    RunFacts,
    Verdict,
    WaitingPoint,
    admit,
    check_answer,
)
from kernel.persistence.base import (
    CancelInfo,
    Channel,
    RunRecordContended,
    StatusChange,
    SubmissionRecord,
)
from kernel.persistence.fsutil import LOCK_TIMEOUT_S, file_lock
from kernel.persistence.relay import Relay
from kernel.persistence.run_store import FileRunStore

logger = logging.getLogger(__name__)

_ATTEMPTS = 5
_LOCK_FILE = "answer.lock"
_CANCEL = "cancel"
_CANCELLABLE = (RunStatus.WAITING_HUMAN, RunStatus.WAITING_HOST)
_REFUSED_EVENT = "interaction.rejected"


@dataclass(frozen=True)
class Context:
    """What one command works with."""

    install_root: Path
    store: FileRunStore
    routes: Mapping[str, Route]
    worker_command: Sequence[str] | None
    config_dir: Path
    clock: Callable[[], datetime]
    environ: Mapping[str, str]


@dataclass(frozen=True)
class _Origin:
    """Who a status change came from, as the run's record names it."""

    by: Literal["person", "session"]
    channel: Channel | Literal["relayed"] | None
    why: str


@dataclass(frozen=True)
class Claim:
    """What a caller says about the channel it came through."""

    channel: str | None = None
    proof: str | None = None


def person() -> dict[str, str]:
    """Return the actor recorded for a person: the account that runs the command."""
    try:
        name = getpass.getuser()
    except (OSError, KeyError) as exc:
        logger.warning("the account has no name: %s", exc)
        name = "user"
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", name)[:100] or "user"
    return {"id": f"human:{safe}", "kind": ActorKind.HUMAN.value}


def _work_tree(folder: Path) -> Path | None:
    """Return the git work tree a folder lies in, if any."""
    return next((path for path in (folder, *folder.parents) if (path / ".git").exists()), None)


def _run_workspaces(store: FileRunStore, run_id: str) -> list[Path]:
    """Return the workspaces a run recorded."""
    try:
        record = store.get_run(run_id)
        found = [Path(w.path) for w in record.workspaces or []]
        requested = worker.requested_workspace(store, run_id)
    except (OSError, ValueError, LookupError) as exc:
        logger.warning("cannot read the workspaces of run %s: %s", run_id, type(exc).__name__)
        return []
    return [*found, requested] if requested else found


def answer_key(ctx: Context, run_ids: Sequence[str]) -> bytes:
    """Return the install's answer key, refusing a place a session is given to read.

    Raises:
        Refusal: key_location_refused.
    """
    trees = (ctx.install_root.parent, _work_tree(ctx.install_root), _work_tree(Path.cwd()))
    roots = [ctx.store.run_root, ctx.install_root, *(tree for tree in trees if tree)]
    for run_id in run_ids:
        roots += _run_workspaces(ctx.store, run_id)
    home = os_user.user_home().resolve()  # the key's own place lies under it
    forbidden = [root for root in roots if root.resolve() != home]
    try:
        return channel_proof.load_or_create_key(ctx.config_dir, forbidden_roots=forbidden)
    except (channel_proof.KeyLocationRefused, channel_proof.KeyFileInvalid, OSError) as exc:
        logger.warning("the answer key cannot be used: %s", exc)
        raise Refusal("key_location_refused", str(exc)) from exc


def load_run(store: FileRunStore, run_id: str) -> run_facts.RunFacts:
    """Read a run this command may act on, or refuse.

    Raises:
        Refusal: run_not_found, run_unreadable or run_not_answerable_here.
    """
    if run_id not in store.list_run_dirs():
        raise Refusal("run_not_found", f"There is no run {run_id}.")
    try:
        facts = run_facts.load(store, run_id)
    except (OSError, ValueError, LookupError) as exc:
        logger.warning("cannot read run %s: %s", run_id, type(exc).__name__)
        raise Refusal("run_unreadable", f"The records of run {run_id} cannot be read.") from exc
    if facts.is_decision:
        text = f"Run {run_id} is a decision run; this command cannot answer or cancel it yet."
        raise Refusal("run_not_answerable_here", text)
    return facts


def _verified(ctx: Context, run_id: str, interaction_id: str, revision: int, claim: Claim,
              response: object) -> str:
    """Return the channel this call came through: a person channel only with its proof."""
    if claim.channel in PERSON_CHANNELS and claim.proof and isinstance(response, dict):
        key = answer_key(ctx, [run_id])
        expected = channel_proof.compute_proof(
            key, run_id, interaction_id, revision, claim.channel, response)
        if channel_proof.proof_matches(expected, claim.proof):
            return str(claim.channel)
    in_session = any(ctx.environ.get(marker) for marker in HOST_CLI_MARKERS)
    return "session" if in_session else "unverified"


def _raw(run_id: str, interaction_id: str, revision: int, response: object) -> dict[str, Any]:
    """Return the submission of a person's answer, as the interaction core takes it."""
    return {"run_id": run_id, "interaction_id": interaction_id,
            "expected_state_revision": revision, "actor": person(),
            "response_schema_id": schema_ids.HUMAN_ANSWER, "response": response}


def _refusal(verdict: Verdict) -> Refusal:
    """Turn the core's rejection into this command's refusal, without the recorded answer."""
    code = verdict.code.value if verdict.code else RejectionCode.SCHEMA_INVALID.value
    details = {k: v for k, v in verdict.details.items() if k != "recorded_answer"}
    return Refusal(code, verdict.message, **details)


def _note_refused(ctx: Context, run_id: str, interaction_id: str, channel: str) -> None:
    """Append the refused attempt and its channel to the run's events."""
    try:
        with file_lock(ctx.store.run_dir(run_id) / "run.lock"):
            seq = max((e.seq for e in ctx.store.read_events(run_id)), default=-1) + 1
            ctx.store.append_event(RunEvent(
                seq=seq, run_id=run_id, kind=_REFUSED_EVENT, at=ctx.clock(),
                detail=RejectionCode.CHANNEL_UNVERIFIED.value,
                refs={"interaction_id": interaction_id[:128], "channel": channel}))
    except (OSError, TimeoutError) as exc:
        logger.warning("cannot record the refused attempt on run %s: %s", run_id, exc)


def _refuse_channel(ctx: Context, run_id: str, interaction_id: str, revision: int,
                    response: object, channel: str) -> Refusal:
    """Let the core refuse an unproven answer, before anything of it is parsed."""
    raw = _raw(run_id, interaction_id, revision, response)
    named = WaitingPoint(interaction_id=interaction_id, gate_id=None, state_revision=revision)
    facts = RunFacts(run_id, issued=frozenset({interaction_id}))
    _note_refused(ctx, run_id, interaction_id, channel)
    return _refusal(check_answer(raw, named, facts, channel=channel))


def _checked(ctx: Context, run_id: str, raw: dict[str, Any], channel: str) -> Verdict:
    """Check an unanswered question's answer: the core first, then the run's route.

    Raises:
        Refusal: route_unavailable or answer_refused; nothing is recorded then.
    """
    facts = load_run(ctx.store, run_id)
    pending = open_questions(facts)
    named = [p for p in pending if p.id == raw["interaction_id"]]
    packet = next(iter(named or pending), None)
    waiting = None
    if packet is not None:
        waiting = WaitingPoint(
            interaction_id=packet.id, gate_id=None, choices=tuple(packet.choices),
            state_revision=packet.state_revision, free_text_allowed=packet.free_text_allowed,
            structured_allowed=packet.structured_allowed,
            subject_ids=tuple(packet.subject_ids))
    issued = RunFacts(run_id, issued=frozenset(facts.packets))
    verdict = check_answer(raw, waiting, issued, channel=channel)
    if verdict.ok:
        _route_accepts(ctx, facts, raw["response"])
    return verdict


def _route_accepts(ctx: Context, facts: run_facts.RunFacts, response: dict[str, Any]) -> None:
    """Refuse an answer the run could not be continued with."""
    run_id = facts.record.run_id
    try:
        check, _ = answer_entry(ctx.routes, facts.record.route)
    except RouteCannotContinue as exc:
        logger.warning("run %s: %s", run_id, exc)
        raise Refusal("route_unavailable", f"Nothing was recorded: {exc}.") from exc
    try:
        check(run_id, dict(response), install_root=ctx.install_root)
    except (ValueError, OSError, RuntimeError) as exc:
        logger.warning("run %s: the route refused the answer (%s)", run_id, type(exc).__name__)
        raise Refusal("answer_refused", str(exc)) from exc


def _change(ctx: Context, run_id: str, allowed: tuple[RunStatus, ...], origin: _Origin,
            changes: Mapping[str, Any]) -> RunStatus | None:
    """Write a status the person gave the run.

    Returns None once written, else the status judged in the last attempt, which did not
    allow it.
    """
    for _ in range(_ATTEMPTS):
        record = ctx.store.get_run(run_id)
        if record.status not in allowed or record.cancel is not None:
            return record.status
        at = ctx.clock()
        change = StatusChange(by=origin.by, channel=origin.channel, at=at, why=origin.why)
        updated = record.model_copy(
            update={**changes, "updated_at": at, "last_status_change": change})
        if ctx.store.compare_and_update(updated, record.state_revision):
            return None
    raise RunRecordContended(run_id)


def _person_channel(channel: str | None) -> Channel:
    """Narrow a verified channel to the two person channels."""
    return "atlas" if channel == "atlas" else "terminal"


@contextmanager
def _answering(ctx: Context, run_id: str) -> Iterator[None]:
    """Hold the run's answer lock; a command that keeps it is named instead of the lock.

    Raises:
        Refusal: run_still_running.
    """
    try:
        with liveness.taking(ctx.store.run_dir(run_id) / _LOCK_FILE, LOCK_TIMEOUT_S):
            yield
    except liveness.Taken as exc:
        logger.warning("run %s: another command holds its answer lock: %s", run_id, exc)
        text = (f"Another command is still answering or cancelling run {run_id}; "
                "nothing was recorded. Try again once it has ended.")
        raise Refusal("run_still_running", text) from exc


def _origin(entry: SubmissionRecord) -> _Origin:
    """Return who gave the recorded answer, whichever command carries it out."""
    if entry.relay is not None:
        why = (f"a {entry.relay.passed_on_by} session passed on the person's words: "
               f"\u201c{entry.relay.words}\u201d")
        return _Origin("session", "relayed", why)
    known = _person_channel(entry.channel) if entry.channel in PERSON_CHANNELS else None
    return _Origin("person", known, "the person answered")


def _go_on(ctx: Context, run_id: str, interaction_id: str, origin: _Origin) -> None:
    """Say a waiting run runs again and start its process, held so that it never reads as dead."""
    try:
        with launch.starting(ctx.store.run_dir(run_id)):
            if _change(ctx, run_id, (RunStatus.WAITING_HUMAN,), origin,
                       {"status": RunStatus.RUNNING, "failure": None}) is None:
                worker.start_continuation(
                    ctx.store, run_id, interaction_id, ctx.install_root, ctx.worker_command,
                    ctx.routes)
    except liveness.Taken as exc:
        logger.warning("run %s: a process is already being started: %s", run_id, exc)
        text = (f"The answer is recorded, but run {run_id} is still being started by another "
                "command; give the same answer again if it stays waiting.")
        raise Refusal("run_still_running", text) from exc


def require_open(ctx: Context, run_id: str) -> None:
    """Refuse a run that takes no answer here, whatever the answer is.

    Raises:
        Refusal: run_not_found, run_unreadable, run_not_answerable_here or run_signed_off.
    """
    if sign_off.of(ctx.store, load_run(ctx.store, run_id).record):
        raise Refusal("run_signed_off", sign_off.closed_text(run_id))


def accept(ctx: Context, run_id: str, interaction_id: str, revision: int, response: object,
           channel: str, relay: Relay | None = None) -> dict[str, Any]:
    """Check an answer, record it once and continue the run with it in its own process.

    Args:
        ctx: The command's context.
        run_id: The waiting run.
        interaction_id: The question.
        revision: The state revision the answer was written against.
        response: The answer object.
        channel: The channel the caller established.
        relay: Who passed the answer on and the person's words, for the channel `relayed`.

    Returns:
        dict: {run_id, interaction_id, accepted, replayed, channel, recorded_at} of the recorded
            answer, and its relay block if it was passed on.

    Raises:
        Refusal: With the core's code or one of this command's; no answer is recorded then.
    """
    raw = _raw(run_id, interaction_id, revision, response)
    with _answering(ctx, run_id):
        admission = admit(ctx.store, run_id, raw,
                          lambda: _checked(ctx, run_id, raw, channel),
                          channel=channel, clock=ctx.clock, relay=relay)
        entry = admission.entry
        if entry is None:
            raise _refusal(admission.verdict)
        # The same answer again starts a run that died between the ledger and its status; an
        # answer to an earlier question must not.
        unstarted = admission.created or interaction_id == newest_question(
            load_run(ctx.store, run_id))
        if unstarted:
            _go_on(ctx, run_id, interaction_id, _origin(entry))
    passed_on = {"relay": entry.relay.model_dump(mode="json")} if entry.relay else {}
    return {"run_id": run_id, "interaction_id": interaction_id, "accepted": True,
            "replayed": not admission.created, "channel": entry.channel,
            "recorded_at": entry.accepted_at.isoformat(), **passed_on}


def submit(ctx: Context, run_id: str, interaction_id: str, revision: int, response: object,
           claim: Claim) -> dict[str, Any]:
    """Record a person's answer once and continue the run with it in its own process.

    Args:
        ctx: The command's context.
        run_id: The waiting run.
        interaction_id: The question.
        revision: The state revision the answer was written against.
        response: The answer object, or None if it could not be read.
        claim: The channel and proof the caller offers.

    Returns:
        dict: What `accept` returns.

    Raises:
        Refusal: With the core's code or one of this command's; no answer is recorded then.
    """
    require_open(ctx, run_id)
    channel = _verified(ctx, run_id, interaction_id, revision, claim, response)
    if channel not in PERSON_CHANNELS:
        raise _refuse_channel(ctx, run_id, interaction_id, revision, response, channel)
    return accept(ctx, run_id, interaction_id, revision, response, channel)


def cancel(ctx: Context, run_id: str, claim: Claim) -> dict[str, Any]:
    """Cancel a waiting run for the person; drafted files and the run's folder stay.

    Returns:
        dict: {run_id, status, channel}.

    Raises:
        Refusal: run_not_found, run_not_answerable_here, channel_unverified or
            run_not_cancellable; nothing is changed then.
    """
    load_run(ctx.store, run_id)
    channel = _verified(ctx, run_id, _CANCEL, 0, claim, {})
    if channel not in PERSON_CHANNELS:
        raise Refusal(RejectionCode.CHANNEL_UNVERIFIED.value,
                      "the cancel did not arrive through a verified person channel",
                      channel=channel)
    verified = _person_channel(channel)
    with _answering(ctx, run_id):
        info = CancelInfo(by=person()["id"], at=ctx.clock(), channel=verified)
        judged = _change(ctx, run_id, _CANCELLABLE,
                         _Origin("person", verified, "the person cancelled the run"),
                         {"status": RunStatus.CANCELLED, "cancel": info})
        if judged is not None:
            text = f"Run {run_id} is {judged.value}; only a run that waits can be cancelled."
            raise Refusal("run_not_cancellable", text)
    return {"run_id": run_id, "status": "cancelled", "channel": verified}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: `accept` is shared with a passed-on answer; the status change
#   names who the recorded answer came from. (#DK-900f-1-v)
# - 2026-12-30 [frontend-coder]: No answer to a signed-off run. (#BO-4600f-5)
# - 2026-12-25 [python-coder]: One answer and one cancel operation over the interaction core.
#   The channel is verified before the answer is parsed. (#DK-900f-1) (#DK-900f-1-iv)
# - 2026-12-25 [python-coder]: A repeated answer starts a run that still waits on it.
#   (#DK-900d-2)
# - 2026-12-26 [python-coder]: The run is held while its answered process starts, so it never
#   reads as dead. (#DK-900f-2)
# - 2026-12-26 [python-coder]: A held answer lock is refused as run_still_running. (#DK-900f-2)
# - 2026-12-27 [python-coder]: A refused cancel names the status it was judged against.
#   (#DK-900f-2-iii)
# ====================================================================
