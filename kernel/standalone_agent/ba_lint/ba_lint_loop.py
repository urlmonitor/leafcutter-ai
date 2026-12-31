"""
MODULE: kernel.standalone_agent.ba_lint.ba_lint_loop
GOAL: Draft criteria once, lint the actual staged change, correct at most once, and publish only
    a validated batch with its repair manifest.
BUSINESS CONTEXT: DK-700f-5 and -5-i to -5-iv. At most two specialist calls per run, whatever the
    caller configures. Scope breaches, empty diffs and checker errors stop without a retry. An
    interrupted publication is replayed under the same invocation identity, without a call.
ARCHITECTURE: Each round is one run of the generic graph factory (DK-700f-4): a pre-node hook
    opens the disposable snapshot and a post-validator hook stages and lints the private
    candidate, persisting the round's evidence before anything is published. The evidence
    directory is the only resume state.
"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
from typing import Any, cast

import yaml

from kernel.standalone_agent import output, runner
from kernel.standalone_agent.ba.claude import Correction
from kernel.standalone_agent.ba.records import Proposal
from kernel.standalone_agent.ba_lint import ac_lint
from kernel.standalone_agent.ba_lint.ac_snapshot import (
    ScopeBreach, Snapshot, SnapshotError, open_snapshot,
)
from kernel.standalone_agent.errors import (
    OutputRejectedError, fail_admission, fail_output_rejected,
)
from kernel.standalone_agent.graph.factory import build_specialist_graph
from kernel.standalone_agent.graph.hooks import (
    DEFAULT_RIGHT, GraphConfiguration, HookContext, HookRejection, TrustedHook,
)
from kernel.standalone_agent.invocation import BaInput, build_invocation
from kernel.standalone_agent.parent_lookup import RequestDetail
from kernel.standalone_agent.schemas import FLOW_FIELDS

logger = logging.getLogger(__name__)

#: One draft and at most one correction; deliberately not configurable.
MAX_SPECIALIST_CALLS = 2
MANIFEST = "repair-manifest.json"
_PIN = "prenode.pin-snapshot-base"
_LINT = "postvalidator.lint-staged-batch"
_FIXABLE = "rejected-ba-fixable"
_REJECTED = "rejected-with-evidence"


@dataclass(frozen=True)
class LoopRun:
    """The run's final disposition and the evidence of every round actually run."""

    disposition: str
    rounds: list[dict[str, Any]]


@dataclass(frozen=True)
class _Settings:
    """What every round of one run shares."""

    assignment: dict[str, Any]
    workspace: Path
    install_root: Path
    output_dir: Path
    evidence_dir: Path
    base: str
    scope: dict[str, list[str]]
    provider: str


def _write_round(evidence_dir: Path, record: dict[str, Any]) -> None:
    """Write one round's evidence atomically."""
    target = evidence_dir / f"round-{record['round_index']}.json"
    partial = target.with_suffix(".partial")
    try:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(partial, target)
    except OSError as exc:
        fail_output_rejected(f"Cannot write round evidence: {exc}")


def _load_rounds(evidence_dir: Path) -> list[dict[str, Any]]:
    """Read the rounds already run, in order."""
    try:
        records = [json.loads(path.read_text(encoding="utf-8"))
                   for path in evidence_dir.glob("round-*.json")]
    except (OSError, ValueError) as exc:
        fail_admission(f"Unreadable round evidence: {exc}")
    return sorted(records, key=lambda record: record["round_index"])


def _judge(snapshot: Snapshot, settings: _Settings, record: dict[str, Any]) -> str:
    """Stage and lint the round's drafts, filling ``record``; return the disposition."""
    try:
        staged = snapshot.stage(record["drafts"])
        record.update(staged_files=staged.files, repairs=staged.repairs,
                      staged_diff_file_count=len(staged.files))
        if not staged.files:
            return "stopped-empty-diff"
        outcome = ac_lint.lint(snapshot.root, settings.install_root, staged.files)
    except ScopeBreach as exc:
        record["offending"] = exc.offending
        return "stopped-scope-breach"
    except SnapshotError as exc:
        record["error"] = str(exc)
        return "stopped-checker-failure"
    record.update(checks=outcome.checks, diagnostics=outcome.diagnostics)
    if not outcome.sound:
        return "stopped-checker-failure"
    if outcome.passed:
        return "accepted"
    budget_left = record["kind"] == "draft" and MAX_SPECIALIST_CALLS > 1
    return _FIXABLE if outcome.fixable and budget_left else _REJECTED


def _reject_publication(evidence_dir: Path, record: dict[str, Any], error: Exception) -> None:
    """Record a refused publication, so that no later run replays it."""
    record.update(disposition=_REJECTED, error=str(error))
    _write_round(evidence_dir, record)


def _registry(settings: _Settings, record: dict[str, Any], stack: ExitStack) -> dict[str, TrustedHook]:
    """The loop's own two trusted hooks for one round."""
    opened: list[Snapshot] = []

    def pin(_ctx: HookContext) -> None:
        """Open the round's disposable snapshot at the pinned base."""
        opened.append(stack.enter_context(open_snapshot(
            settings.workspace, base=settings.base, install_root=settings.install_root,
            scope=settings.scope)))

    def lint_batch(ctx: HookContext) -> None:
        """Stage and lint the private candidate, persist the evidence, reject unless it passed."""
        candidate = ctx.candidate
        if candidate is None:
            fail_output_rejected("No candidate reached the lint hook")
        record.update(
            invocation_id=candidate.invocation_id,
            input_fingerprint=candidate.diagnostics["input_fingerprint"],
            usage=[usage.model_dump(mode="json") for usage in candidate.usage],
            drafts={p.filename: yaml.safe_dump(p.data, sort_keys=False, allow_unicode=True)
                    for p in ctx.proposals},
        )
        record["disposition"] = _judge(opened[0], settings, record)
        if record["disposition"] != "accepted":
            _write_round(settings.evidence_dir, record)
            raise HookRejection(record["disposition"])
        # A lint pass is not acceptance: validation has not run yet.
        _write_round(settings.evidence_dir, {**record, "disposition": _REJECTED})

    return {_PIN: TrustedHook("pre-node", pin), _LINT: TrustedHook("post-validator", lint_batch)}


def _new_record(index: int, kind: str) -> dict[str, Any]:
    """An empty evidence record for one round."""
    return {"round_index": index, "kind": kind, "checks": [], "diagnostics": [], "repairs": [],
            "staged_files": [], "staged_diff_file_count": 0}


def _run_round(settings: _Settings, rounds: list[dict[str, Any]]) -> dict[str, Any]:
    """Run one draft or correction through the generic graph and return its evidence."""
    # Only acceptance writes a manifest, so one present before this round is foreign.
    if (settings.output_dir / MANIFEST).exists():
        fail_output_rejected(f"The output directory already holds a foreign {MANIFEST}")
    previous = rounds[-1] if rounds else None
    correction = None if previous is None else Correction(
        approved_facts={key: settings.assignment[key]
                        for key in ("goal", "parent", "flow", "nodes", "mock_data")},
        rejected_draft=previous["drafts"], diagnostics=previous["diagnostics"])
    record = _new_record(len(rounds) + 1, "correction" if previous else "draft")
    rights = frozenset({"run-specialist", DEFAULT_RIGHT})
    with ExitStack() as stack:
        graph = build_specialist_graph(
            settings.assignment.get("role", ""), install_root=settings.install_root,
            registry=_registry(settings, record, stack), caller_rights=rights, grant=rights,
            config=GraphConfiguration(hooks=[_PIN, _LINT]), mandatory_hooks=(_PIN, _LINT))
        try:
            run = graph.run(settings.assignment, workspace=settings.workspace,
                            output_dir=settings.output_dir, provider=settings.provider,
                            correction=correction,
                            on_validated=lambda: _write_round(settings.evidence_dir, record))
        except OutputRejectedError as exc:
            if "invocation_id" in record:  # the round has evidence to correct
                logger.warning("Publication refused: %s", exc)
                _reject_publication(settings.evidence_dir, record, exc)
            raise
    if run.disposition == "accepted":
        _publish_manifest(settings, record)
    return record


def _publish_manifest(settings: _Settings, record: dict[str, Any]) -> None:
    """Publish the repair manifest, last, so its presence marks a complete publication."""
    text = json.dumps({"repairs": record["repairs"]}, indent=2, sort_keys=True)
    output.write_manifest(settings.output_dir, MANIFEST, text)


def _check_own_manifest(settings: _Settings, accepted: dict[str, Any]) -> None:
    """Refuse a present manifest whose repairs are not the accepted round's repairs."""
    try:
        content = json.loads((settings.output_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail_output_rejected(f"Unreadable {MANIFEST}: {exc}")
    if not isinstance(content, dict) or content.get("repairs") != accepted["repairs"]:
        fail_output_rejected(f"The {MANIFEST} present does not belong to the accepted round")


def _replay(settings: _Settings, rounds: list[dict[str, Any]]) -> None:
    """Finish an interrupted publication from the accepted round's own evidence."""
    accepted = rounds[-1]
    admitted = runner.admit_assignment(
        settings.assignment, workspace=settings.workspace, install_root=settings.install_root,
        output_dir=settings.output_dir)
    proposals = [Proposal(name, yaml.safe_load(text)) for name, text in accepted["drafts"].items()]
    flow = admitted.flow_ctx
    if isinstance(flow, RequestDetail):
        fail_admission("The lint loop needs an assignment with flow, nodes and mock_data")
    try:
        output.write_batch(
            admitted.output_target, proposals, [p.filename for p in proposals],
            admitted.schemas["ac-store"], parent=admitted.parent_meta.id, flow=flow,
            catalog=admitted.ba_input["mock_data"], resume=True)
    except OutputRejectedError as exc:
        logger.warning("Replayed publication refused: %s", exc)
        _reject_publication(settings.evidence_dir, accepted, exc)
        raise
    _publish_manifest(settings, accepted)
    replayed = {**accepted, "round_index": len(rounds) + 1, "kind": "replay", "usage": []}
    _write_round(settings.evidence_dir, replayed)
    rounds.append(replayed)


def _check_same_input(settings: _Settings, rounds: list[dict[str, Any]]) -> None:
    """Refuse to resume evidence that belongs to another input."""
    ba_input = {key: settings.assignment.get(key) for key in ("parent", "flow", "nodes", "mock_data")}
    if rounds[0]["input_fingerprint"] != build_invocation(cast(BaInput, ba_input)).input_fingerprint:
        fail_admission("The evidence directory belongs to a different input")


def run_ba_lint_loop(
    assignment: dict[str, Any], *, workspace: Path, install_root: Path, output_dir: Path,
    evidence_dir: Path, base: str, scope: dict[str, list[str]], provider: str = "scripted",
) -> LoopRun:
    """Draft, lint and correct once; publish only a validated batch.

    Args:
        assignment: The parsed outer assignment (as for run_assignment).
        workspace: The consumer repository the run is confined to.
        install_root: The deployed .leafcutter install root.
        output_dir: Where the accepted batch and repair manifest are published.
        evidence_dir: Where each round's evidence is written; reusing it resumes the run.
        base: The pinned base revision the snapshot is taken at.
        scope: allowed_parents, allowed_components and allowed_id_prefixes.
        provider: The selected backend, the same for both calls.

    Returns:
        LoopRun: accepted, rejected-with-evidence, stopped-checker-failure,
            stopped-scope-breach or stopped-empty-diff, with the rounds run.

    Raises:
        AdmissionError: If the assignment or evidence is invalid, or the assignment names no
            flow with its nodes and mock data.
        ProviderUnavailableError: If the selected provider cannot run.
        OutputRejectedError: If publication is refused.
    """
    if any(key not in assignment for key in FLOW_FIELDS):
        fail_admission("The lint loop needs an assignment with flow, nodes and mock_data")
    settings = _Settings(assignment, workspace.resolve(), install_root.resolve(),
                         output_dir.resolve(), evidence_dir.resolve(), base, scope, provider)
    rounds = _load_rounds(settings.evidence_dir)
    if rounds:
        _check_same_input(settings, rounds)
        if rounds[-1]["disposition"] == "accepted":
            if (settings.output_dir / MANIFEST).exists():
                _check_own_manifest(settings, rounds[-1])
            else:
                _replay(settings, rounds)
    while len(rounds) < MAX_SPECIALIST_CALLS and (
            not rounds or rounds[-1]["disposition"] == _FIXABLE):
        try:
            rounds.append(_run_round(settings, rounds))
        except SnapshotError as exc:
            # No specialist call was made, so no round is recorded.
            logger.warning("Snapshot unavailable before the specialist call: %s", exc)
            return LoopRun("stopped-checker-failure", rounds)
    return LoopRun(rounds[-1]["disposition"], rounds)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 12:00 [python-coder]: New module. Replay publishes the stored drafts instead of calling
#   the specialist again, so it can never consume the correction budget. (#DK-700f-5)
# - 2026-12-23 [python-coder]: A round is persisted as accepted only after validation passed, and is
#   turned into a rejection when publication is refused, so replay cannot publish it. (#DK-700f-5)
# - 2026-12-24 [python-coder]: A manifest present before a round, or one on resume whose repairs differ
#   from the accepted round's, is refused; its presence alone proves nothing. (#DK-700f-5-v)
# - 2026-12-28 [python-coder]: An assignment without a flow is refused before any call; the loop
#   corrects flow drafts only. (#DK-900d-1-ii)
# ====================================================================
