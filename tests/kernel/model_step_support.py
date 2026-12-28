"""
MODULE: tests.kernel.model_step_support
GOAL: Shared recorded run state, step definitions and the provider double of the DK-900b-2 tests.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i. Every model step of every route starts from named keys
    of the recorded run state; these tests stay offline.
ARCHITECTURE: Not a test module. The double replaces run_assignment inside
    kernel.standalone_agent.graph_node, so the real one-node graph still runs.

THE CONTRACT THE TESTS PIN (names the coder must provide):

kernel/graphs/model_step.py
    ModelStep(step_id, state_keys: tuple[str, ...], assignment: Mapping)  -- ``assignment`` is the
        role's fixed assignment fields without ``goal``; ``goal`` becomes the assembled context.
    StepSettings(allowance_tokens, provider, model_tier, overhead_tokens)
    load_step_settings(step_id, override: Path | None = None) -> StepSettings
    run_model_step(step, state, *, settings, run_store, run_id, workspace, install_root,
        output_dir) -> ModelStepResult
    ModelStepResult: step_id, role, attempt, provider, model_tier, context, state_keys_read,
        context_budget_tokens, precall_tokens, precall_provenance, context_tokens,
        new_input_tokens, cache_write_tokens, cache_read_tokens, over_allowance, invocation, result
    ModelStepStopped(Exception).failure: NodeFailure  (plus allowance_tokens, measured_tokens)
    MissingStateKey(LookupError)

kernel/standalone_agent/providers.py
    Allowance, check_allowance(provider, text, allowance) -> (tokens, provenance)
    count_context(provider, context, *, overhead_tokens) -> (tokens, provenance)
    recorded_context_count(tokens)  -- context manager: the scripted provider's recorded count

kernel/contracts/capability.py
    Usage.cache_write_tokens, Usage.cache_read_tokens (parts of input_tokens, the total)
"""

from __future__ import annotations

import importlib
import json
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from kernel.contracts.capability import CapabilityResult, Usage
from kernel.contracts.enums import ResultStatus
from kernel.persistence.base import RunRecord
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent import graph_node, providers
from kernel.standalone_agent.invocation import new_invocation

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "gr-build-0301"
CRITERION = "CRITERION-MARK the badge shows out-of-stock when stock is 0"
CONVERSATION = "CONVERSATION-MARK I will first look around the repository"
IMPLEMENT_KEYS = ("ac_text", "failing_tests", "red_gate_report", "target_files")
WRITE_TESTS_KEYS = ("ac_text", "flow_ref", "mock_data_records", "target_files")
STATE: dict[str, Any] = {
    "ac_text": CRITERION,
    "failing_tests": ["FAILING-TEST-MARK test_badge_out_of_stock"],
    "red_gate_report": {"verdict": "REDGATE-MARK red for the right reason"},
    "target_files": ["TARGET-MARK scripts/x.py"],
    "flow_ref": "FLOW-MARK leafcutter/availability-badge",
    "mock_data_records": [{"name": "MOCKDATA-MARK Snake Plant", "stock": 0}],
    "test_writer_conversation": [{"role": "assistant", "content": CONVERSATION}],
    "messages": [CONVERSATION],
}
_MARKS = {
    "ac_text": "CRITERION-MARK", "failing_tests": "FAILING-TEST-MARK",
    "red_gate_report": "REDGATE-MARK", "target_files": "TARGET-MARK",
    "flow_ref": "FLOW-MARK", "mock_data_records": "MOCKDATA-MARK",
}


def marks(keys: tuple[str, ...]) -> tuple[set[str], set[str]]:
    """Return the markers a context built from ``keys`` must and must not contain."""
    wanted = {_MARKS[key] for key in keys}
    return wanted, (set(_MARKS.values()) - wanted) | {"CONVERSATION-MARK"}


def assignment(role: str) -> dict[str, Any]:
    """The fixed assignment fields of a build role, without the goal."""
    fields: dict[str, Any] = {
        "role": role, "ac": "UXP-920a-1", "component": "ux-prototyping",
        "criteria": "Given stock 0 Then the badge shows out-of-stock",
        "targets": ["scripts/x.py"],
        "role_policy": {"read_roots": ["scripts"], "write_mode": "proposal-only"},
        "limits": {"reads": 10, "tokens": 100000, "seconds": 60},
    }
    if role == "python-coder":
        fields["supplied_tests"] = ["unit_tests/test_x.py"]
    return fields


class ProviderSpy:
    """Stands in for run_assignment: records every call and answers with recorded usage."""

    def __init__(self, new_input: int = 100, cache_write: int = 0, cache_read: int = 0) -> None:
        """Keep the token counts the provider will report."""
        self.calls: list[dict[str, Any]] = []
        self.counts = (new_input, cache_write, cache_read)
        self.invocations: list[str] = []

    def __call__(self, sent: dict[str, Any], **parameters: Any) -> tuple[Any, CapabilityResult]:
        """Check the allowance as the real run does, then record the assignment and return a
        validated invocation and completed result. A refused call is not recorded.
        """
        tokens, provenance = providers.check_allowance(
            parameters["provider"], sent["goal"], parameters["allowance"])
        self.calls.append({"assignment": json.loads(json.dumps(sent)), **parameters})
        invocation = new_invocation(
            "build.propose-code", "standalone-build-input@1", {"ac": sent["ac"]})
        self.invocations.append(invocation.id)
        new_input, cache_write, cache_read = self.counts
        usage = Usage.model_validate({
            "provider": "host", "input_tokens": new_input + cache_write + cache_read,
            "cache_write_tokens": cache_write, "cache_read_tokens": cache_read,
            "output_tokens": 500, "calls": 1,
        })
        result = CapabilityResult(
            invocation_id=invocation.id, work_item_id=invocation.work_item_id,
            status=ResultStatus.COMPLETED, output_schema_id="standalone-coder-output@1",
            output_payload={"files": ["scripts/x.py"]}, usage=[usage],
            diagnostics={"precall_tokens": tokens, "precall_provenance": provenance},
        )
        return invocation, result

    def install(self, monkeypatch: Any) -> ProviderSpy:
        """Replace the one-node graph's specialist call with this double."""
        monkeypatch.setattr(graph_node, "run_assignment", self)
        return self


def recorded_count(tokens: int) -> AbstractContextManager[None]:
    """The scripted provider's recorded pre-call count, for the duration of a block."""
    importlib.import_module("kernel.graphs.model_step")  # the missing module is named first
    providers = importlib.import_module("kernel.standalone_agent.providers")
    return providers.recorded_context_count(tokens)


def config_file(folder: Path, allowance: int | None = 40_000, provider: str = "scripted",
                overhead: int | None = None) -> Path:
    """Write a configuration override naming the provider and, if given, the other settings.

    The allowance is the AC's 40,000 unless a test says otherwise; the shipped per-step values
    are pinned in test_dk_900b_2_counting_and_trims.
    """
    # A live provider takes only a size that exists (DK-900b-2-iii).
    tier = "standard" if provider == "claude" else "tier-under-test"
    default: dict[str, Any] = {"provider": provider, "model_tier": tier}
    if allowance is not None:
        default["allowance_tokens"] = allowance
    data: dict[str, Any] = {"default": default}
    if overhead is not None:
        data["provider_overhead_tokens"] = {provider: overhead}
    path = folder / f"model_steps-{provider}-{allowance}-{overhead}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_store(folder: Path) -> FileRunStore:
    """A real file run store holding the one build run."""
    store = FileRunStore(folder / "runroot")
    store.create_run(RunRecord(run_id=RUN_ID, root_task_id="task-0301", run_kind="build"))
    return store


def run_step(folder: Path, step_id: str = "implement", *, store: FileRunStore | None = None,
             state: dict[str, Any] | None = None, config: Path | None = None) -> Any:
    """Run one model step through the public entry, with the settings read from configuration."""
    model_step = importlib.import_module("kernel.graphs.model_step")
    role, keys = (("test-writer", WRITE_TESTS_KEYS) if step_id == "write_failing_tests"
                  else ("python-coder", IMPLEMENT_KEYS))
    workspace = folder / "workspace"
    workspace.mkdir(exist_ok=True)
    return model_step.run_model_step(
        model_step.ModelStep(step_id=step_id, state_keys=keys, assignment=assignment(role)),
        STATE if state is None else state,
        settings=model_step.load_step_settings(step_id, config or config_file(folder)),
        run_store=store or make_store(folder), run_id=RUN_ID, workspace=workspace,
        install_root=folder / "install", output_dir=workspace / "results",
    )
