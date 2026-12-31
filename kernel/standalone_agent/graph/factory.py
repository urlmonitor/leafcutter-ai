"""
MODULE: kernel.standalone_agent.graph.factory
GOAL: Build one runnable graph for any role from a single generic, configurable factory around
    the shared specialist runner — ordered optional hooks around exactly one provider call, one
    validation, and one atomic publication, with no per-role generated graph code.
BUSINESS CONTEXT: DK-700f-4 (ADR-083 Decision 5). With zero hooks the graph's events, published
    bytes, disposition and proposal batch equal the direct run_assignment path for the same
    curated input (DK-700f-1 parity). The runner yields a private candidate that is not yet
    externally visible, so every post-validator inspects it before the one publication: a
    rejected candidate publishes zero times, an accepted one exactly once.
ARCHITECTURE: build_specialist_graph() resolves the role's configuration (the caller's, or the
    installed role catalog's ``hooks`` / ``prerequisites`` / ``retry``) through
    kernel.standalone_agent.graph.hooks.resolve_hooks BEFORE any provider can run, then returns
    one SpecialistGraph class for every role. SpecialistGraph.run() drives the stages in a fixed
    order through the runner's admit / produce / validate / publish functions, which are looked
    up at call time. A test-only injected specialist replaces the runner for a distinct fake role
    that is never added to the catalog or to the CLI's supported roles. Plain Python: no
    LangGraph and no scheduler.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any

import yaml

from kernel.contracts.base import new_id
from kernel.contracts.capability import CapabilityResult
from kernel.contracts.enums import ResultStatus
from kernel.contracts.verbatim import VerbatimJson
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent import catalog, runner
from kernel.standalone_agent.ba.claude import Correction
from kernel.standalone_agent.errors import fail_admission, fail_output_rejected
from kernel.standalone_agent.graph.hooks import (
    GraphConfiguration, HookContext, HookRejection, TrustedHook, resolve_hooks,
)
from kernel.standalone_agent.paths import resolve_output_target

#: Every node a run passes through, in order.
NODE_NAMES = ("configure", "preparation", "pre-node", "provider-call", "post-validator",
              "validate", "publish")

_DEFAULT_RETRY = {"max_attempts": 0}
_INJECTED_SCHEMA = "injected-specialist-output@1"


@dataclass(frozen=True)
class GraphRun:
    """One finished run: the shared contract objects, the event trace and the disposition."""

    invocation: CapabilityInvocation | None
    result: CapabilityResult
    events: list[dict[str, str | None]]
    disposition: str


class _RunnerStages:
    """The shared runner's stages for one run of a catalog role."""

    def __init__(self, role: str, install_root: Path, provider: str) -> None:
        """Hold the role, install root and provider for one run.

        Args:
            role: The catalog role the assignment must name.
            install_root: The resolved deployed .leafcutter install root.
            provider: The selected backend.
        """
        self.role, self.install_root, self.provider = role, install_root, provider
        self.admitted: Any = None
        self.candidate: Any = None
        self.files: list[str] = []
        self.correction: Correction | None = None

    def admit(self, ctx: HookContext, workspace: Path) -> None:
        """Admit the assignment through the shared runner before any hook or provider runs.

        Args:
            ctx: The run's hook context (assignment and output directory).
            workspace: The consumer workspace root the run is confined to.
        """
        if ctx.assignment.get("role") != self.role:
            fail_admission(f"The assignment's role does not match the graph's role '{self.role}'")
        self.admitted = runner.admit_assignment(
            ctx.assignment, workspace=workspace, install_root=self.install_root,
            output_dir=ctx.output_dir)
        if self.correction:
            self.admitted = replace(self.admitted, live_context=replace(
                self.admitted.live_context, correction=self.correction))

    def invocation(self) -> CapabilityInvocation | None:
        """Return the admitted run's one validated invocation."""
        return self.admitted.invocation

    def produce(self, ctx: HookContext) -> CapabilityResult:
        """Make the one provider call; the result stays private until it is published.

        Args:
            ctx: The run's hook context; receives the private proposals.

        Returns:
            CapabilityResult: The provider's private candidate result.
        """
        self.candidate = runner.produce_candidate(self.admitted, self.provider)
        ctx.proposals = list(self.candidate.proposals)
        return self.candidate.result

    def validate(self) -> None:
        """Validate the candidate's result and manifest through the shared runner."""
        self.files = runner.validate_candidate(self.admitted, self.candidate, self.provider)

    def publish(self) -> None:
        """Publish the validated batch through the shared runner's one atomic write."""
        runner.publish_candidate(self.admitted, self.candidate, self.files)

    def exclude_from_limit(self, seconds: float) -> None:
        """Leave ``seconds`` of the graph's own check time out of the assignment time limit.

        Args:
            seconds: Wall-clock time spent in pre-node and post-validator hooks.
        """
        self.admitted = replace(self.admitted, started=self.admitted.started + seconds)


class _InjectedStages:
    """Stages for a test-only injected specialist: files come from the injected callable."""

    def __init__(self, specialist: Callable[[HookContext], dict[str, str]]) -> None:
        """Hold the injected specialist callable.

        Args:
            specialist: Called once with the hook context; returns filename -> YAML text.
        """
        self.specialist = specialist
        self.output_target = Path()
        self.files: dict[str, str] = {}

    def admit(self, ctx: HookContext, workspace: Path) -> None:
        """Resolve the confined output location (no catalog admission for a fake role).

        Args:
            ctx: The run's hook context (carries the output directory).
            workspace: The consumer workspace root the run is confined to.
        """
        self.output_target = resolve_output_target(workspace.resolve(), str(ctx.output_dir))

    def invocation(self) -> CapabilityInvocation | None:
        """Return None: an injected specialist has no catalog invocation."""
        return None

    def produce(self, ctx: HookContext) -> CapabilityResult:
        """Call the injected specialist once and wrap its files as a private candidate.

        Args:
            ctx: The run's hook context, passed to the specialist.

        Returns:
            CapabilityResult: A completed candidate naming the produced files.
        """
        self.files = dict(self.specialist(ctx))
        names: list[VerbatimJson] = list(sorted(self.files))
        return CapabilityResult(
            invocation_id=new_id("inv"), work_item_id=new_id("work"),
            status=ResultStatus.COMPLETED, output_schema_id=_INJECTED_SCHEMA,
            output_payload={"files": names})

    def exclude_from_limit(self, seconds: float) -> None:
        """Do nothing: an injected specialist has no time limit.

        Args:
            seconds: Wall-clock time spent in pre-node and post-validator hooks (unused).
        """

    def validate(self) -> None:
        """Require safe ``.yaml`` filenames whose text parses as YAML."""
        for name, text in self.files.items():
            if Path(name).name != name or not name.endswith(".yaml"):
                fail_output_rejected(f"Unsafe proposal filename: {name}")
            try:
                yaml.safe_load(text)
            except yaml.YAMLError as exc:
                fail_output_rejected(f"Proposal {name} is not valid YAML: {exc}")

    def publish(self) -> None:
        """Link the staged files in with exclusive creation; roll back on any failure."""
        created: list[Path] = []
        try:
            self.output_target.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=self.output_target, prefix=".proposals-") as directory:
                for name, text in self.files.items():
                    (Path(directory) / name).write_text(text, encoding="utf-8")
                for name in self.files:
                    os.link(Path(directory) / name, self.output_target / name)
                    created.append(self.output_target / name)
        except OSError as exc:
            for path in created:
                path.unlink(missing_ok=True)
            fail_output_rejected(f"Publication failed: {exc}")


class SpecialistGraph:
    """The one graph class every role uses; only its configuration differs."""

    node_names = NODE_NAMES

    def __init__(
        self, role: str, hooks: list[str], registry: Mapping[str, TrustedHook], *,
        install_root: Path, prerequisites: list[str], retry: dict[str, Any],
        injected: Callable[[HookContext], dict[str, str]] | None = None,
    ) -> None:
        """Hold one role's resolved configuration.

        Keyword-only: ``install_root`` is the deployed .leafcutter install root,
        ``prerequisites`` and ``retry`` the role's declared prerequisites and bounded retry
        options, and ``injected`` a test-only specialist replacing the shared runner (or None).

        Args:
            role: The role id this graph runs.
            hooks: The admitted hook ids, grouped by phase.
            registry: The trusted callable registry the hook ids resolved in.
        """
        self.role, self.hooks, self.prerequisites, self.retry = role, hooks, prerequisites, retry
        self._registry, self._install_root, self._injected = registry, install_root, injected

    def _fire(self, phase: str, ctx: HookContext, events: list[dict[str, str | None]]) -> None:
        """Run this phase's hooks in declared order, recording one event before each.

        Args:
            phase: The phase whose hooks fire now.
            ctx: The run's hook context handed to each hook.
            events: The run's event trace, appended to before each hook runs.
        """
        for hook_id in self.hooks:
            hook = self._registry[hook_id]
            if hook.phase == phase:
                events.append({"phase": phase, "hook_id": hook_id})
                hook.func(ctx)

    def _fire_untimed(
        self, phase: str, ctx: HookContext, events: list[dict[str, str | None]],
        stages: _RunnerStages | _InjectedStages,
    ) -> None:
        """Fire ``phase`` and leave its wall-clock time out of the assignment time limit.

        The pre-node and post-validator hooks are the graph's own checks; their time must not
        spend the specialist's ``limits.seconds``. The time is excluded even when a hook raises.

        Args:
            phase: The phase whose hooks fire now.
            ctx: The run's hook context handed to each hook.
            events: The run's event trace.
            stages: The run's stages, told how long the phase took.
        """
        began = monotonic()
        try:
            self._fire(phase, ctx, events)
        finally:
            stages.exclude_from_limit(monotonic() - began)

    def run(
        self, assignment: dict[str, Any], *, workspace: Path, output_dir: Path,
        provider: str = "scripted", correction: Correction | None = None,
        on_validated: Callable[[], None] | None = None,
    ) -> GraphRun:
        """Run the graph once: hooks around one provider call, then validate and publish.

        Keyword-only: ``workspace`` is the consumer workspace root the run is confined to,
        ``output_dir`` the directory the validated proposals are published into, and
        ``provider`` the selected backend ('scripted' is the offline default) and ``correction``
        the typed corrective input of a second call (catalog roles only). ``on_validated`` is
        called once validation passed, immediately before publication.

        Args:
            assignment: The parsed outer assignment (same as run_assignment's).

        Returns:
            GraphRun: The shared contract objects, the event trace, and ``accepted`` or
                ``rejected`` (a post-validator rejected the candidate; nothing was published).

        Raises:
            AdmissionError: If the assignment, role or a prerequisite is invalid.
            ProviderUnavailableError: If the selected provider cannot run.
            OutputRejectedError: If the candidate or the publication is invalid.
        """
        events: list[dict[str, str | None]] = [{"phase": "configure", "hook_id": None}]
        stages = (_InjectedStages(self._injected) if self._injected
                  else _RunnerStages(self.role, self._install_root.resolve(), provider))
        ctx = HookContext(role=self.role, assignment=assignment, output_dir=output_dir)
        if isinstance(stages, _RunnerStages):
            stages.correction = correction
        stages.admit(ctx, workspace)
        self._fire("preparation", ctx, events)
        self._fire_untimed("pre-node", ctx, events, stages)
        events.append({"phase": "provider-call", "hook_id": None})
        ctx.candidate = stages.produce(ctx)
        try:
            self._fire_untimed("post-validator", ctx, events, stages)
        except HookRejection:
            return GraphRun(stages.invocation(), ctx.candidate, events, "rejected")
        events.append({"phase": "validate", "hook_id": None})
        stages.validate()
        if on_validated:
            on_validated()
        events.append({"phase": "publish", "hook_id": None})
        stages.publish()
        return GraphRun(stages.invocation(), ctx.candidate, events, "accepted")


def _role_entry(role: str, install_root: Path, injected: object) -> dict[str, Any]:
    """The installed catalog entry for ``role`` ({} for an injected role, never cataloged).

    Args:
        role: The role id to look up.
        install_root: The deployed .leafcutter install root.
        injected: The injected specialist for ``role``, or None for a catalog role.

    Returns:
        dict[str, Any]: The role's catalog entry.
    """
    if injected is not None:
        return {}
    roles = catalog.load_catalog(install_root.resolve())["roles"]
    if role not in roles:
        fail_admission(f"Unknown role '{role}'. No provider started.")
    return roles[role]


def build_specialist_graph(
    role: str, *, install_root: Path, registry: Mapping[str, TrustedHook],
    caller_rights: frozenset[str], grant: frozenset[str],
    config: GraphConfiguration | None = None, mandatory_hooks: tuple[str, ...] = (),
    injected_specialists: Mapping[str, Callable[[HookContext], dict[str, str]]] | None = None,
) -> SpecialistGraph:
    """Configure one role's graph, refusing an unsafe configuration before anything can run.

    Keyword-only: ``install_root`` is the deployed .leafcutter install root; ``registry`` the
    trusted callable registry (the only place a hook id can resolve); ``caller_rights`` and
    ``grant`` the rights the effective caller and the invocation hold; ``config`` the declared
    hooks (None reads the role's ordered ``hooks`` from the catalog); ``mandatory_hooks`` the
    template-declared hook ids the caller can neither omit nor disable; ``injected_specialists``
    test-only specialists keyed by a distinct fake role id, never added to the catalog or the
    CLI's supported roles.

    Args:
        role: The role to build for (a catalog role, or a key of ``injected_specialists``).

    Returns:
        SpecialistGraph: The runnable graph (same class for every role).

    Raises:
        AdmissionError: If the role is unknown (GraphConfigurationError for a refused
            configuration).
    """
    injected = (injected_specialists or {}).get(role)
    entry = _role_entry(role, install_root, injected)
    declared = config if config is not None else GraphConfiguration(hooks=list(entry.get("hooks", [])))
    hooks = resolve_hooks(declared, registry, caller_rights=caller_rights, grant=grant,
                          mandatory=mandatory_hooks)
    return SpecialistGraph(
        role, hooks, registry, install_root=install_root,
        prerequisites=list(entry.get("prerequisites", [])),
        retry=dict(entry.get("retry", _DEFAULT_RETRY)), injected=injected,
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 [python-coder]: New module. One generic factory and one graph class for every
#   role, driving the runner's admit/produce/validate/publish stages so guards inspect the
#   private candidate before the single atomic publication. (#DK-700f-4)
# - 2026-12-22 12:00 [python-coder]: run() accepts a correction for a second call and hands the private
#   proposals to post-validator hooks. (#DK-700f-5)
# - 2026-12-23 [python-coder]: run() takes on_validated, so a caller can record acceptance only after
#   validation and before the write that may be interrupted. (#DK-700f-5)
# ====================================================================
