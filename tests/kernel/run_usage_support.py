"""
MODULE: tests.kernel.run_usage_support
GOAL: Shared recorded runs, provider usage figures and model-step driver of the DK-900c tests.
BUSINESS CONTEXT: DK-900c-1, -1-i, -2, -2-i. No test calls a model: figures are given, and the
    run dataset is the approved mock data.
ARCHITECTURE: Not a test module. The interface the coder must provide:

kernel/observability/run_usage.py  (loads no LangGraph; reads run-store files only)
    record_usage(store, run_id, step_id, *, agent, provider, usage: list[Usage])
        First write wins. `provider` is who served the step ('claude' | 'scripted'). `usage` is
        the step's StepRun.usage as it is today (input_tokens is the total WITH both cache
        parts). An empty list (code step) records nothing.
    read_records(store, run_id) -> records in step order, each a mapping or a model with:
        run_id, step_id, agent, provider, model_id, usage_kind, source, input_tokens (new input
        only), output_tokens, cache_write_tokens, cache_read_tokens, total_tokens,
        unknown_reason (None when known), reported_in_live_totals
    breakdown(store, run_id) -> one JSON document
        {run_id, baseline_ref,
         steps: [{step_id, node_id, <four counts>, total_tokens, model_id}],   # run order
         totals: {<four counts>, total_tokens, incomplete, incomplete_steps, usage_kind}}
    live_summary(store) -> {run_ids: [...], totals: {...}}   # live runs only
    comparison(store, run_id) -> None for a run that is not live
"""

from __future__ import annotations

import importlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kernel.contracts.capability import Usage
from kernel.persistence.base import RunRecord, StepRun
from unit_tests.standalone_agent.build_pair import _build_pair_support as build

ROOT = Path(__file__).resolve().parents[2]
MOCK = ROOT / "docs/product-truth/mock-data/leafcutter/standalone-agent-runner.mock.json"
BUILD, PLAN, OFFLINE = "gr-build-0301", "gr-plan-0201", "gr-build-0311"
COUNTS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")
FIELDS = (*COUNTS, "total_tokens")
MODEL = "claude-opus-5-5"
ROLES = {"write_failing_tests": "test-writer", "implement": "python-coder",
         "review": "pr-reviewer", "prepare_wrong_versions": "test-breaker",
         "itpo_enrich": "it-po"}


def usage_module() -> Any:
    """The library this lane adds."""
    return importlib.import_module("kernel.observability.run_usage")


def mock_records(entity: str, run_id: str) -> list[dict[str, Any]]:
    """The approved records of one run, in the dataset's order."""
    data = json.loads(MOCK.read_text(encoding="utf-8"))
    return [r for r in data["entities"][entity]["records"] if r["graph_run"] == run_id]


def usage_of(new: int, out: int, write: int, read: int, model: str | None = MODEL) -> Usage:
    """A live call's Usage as the kernel holds it: input_tokens includes both cache parts."""
    return Usage(provider="host", model_id=model, calls=1, input_tokens=new + write + read,
                 output_tokens=out, cache_write_tokens=write, cache_read_tokens=read)


def missing_usage() -> Usage:
    """A live call whose provider response carried no usage counts."""
    return Usage(provider="host", model_id=MODEL, calls=1)


def scripted_usage() -> Usage:
    """What the offline stand-in really reports: no cache counts at all."""
    return Usage(provider="native", model_id="scripted-offline", input_tokens=0,
                 output_tokens=0, cost_usd=0.0, cost_provenance="reported", calls=0)


def new_run(store: Any, run_id: str, run_kind: str = "build") -> Any:
    store.create_run(RunRecord(run_id=run_id, root_task_id="task-0301", run_kind=run_kind))
    return store


def add_step(store: Any, run_id: str, step_id: str, node_id: str,
             usage: Usage | None = None, provider: str = "claude") -> None:
    """Record a step as a route does, then, for a model step, its usage record."""
    used = [] if usage is None else [usage]
    store.append_step_run(run_id, StepRun(
        id=step_id, node_id=node_id, node_kind="model" if used else "code",
        model_called=bool(used), context_tokens=0, state_keys_read=[], outcome="completed",
        usage=used))
    if used:
        usage_module().record_usage(store, run_id, step_id, agent=ROLES.get(node_id, node_id),
                                    provider=provider, usage=used)


def mock_run(store: Any, run_id: str) -> Any:
    """Write one run of the approved dataset: every node run, its usage where it has one."""
    new_run(store, run_id)
    served = {r["node_run"]: r for r in mock_records("NodeTokenUsage", run_id)}
    for node in mock_records("GraphNodeRun", run_id):
        row, usage = served.get(node["id"]), None
        if row:
            usage = (scripted_usage() if row["provider"] == "scripted"
                     else usage_of(row["input_tokens"], row["output_tokens"],
                                   row["cache_write_tokens"], row["cache_read_tokens"],
                                   model=row["model_id"]))
        add_step(store, run_id, node["id"], node["node_id"], usage,
                 row["provider"] if row else "claude")
    return store


def as_dict(record: Any) -> dict[str, Any]:
    return dict(record) if isinstance(record, dict) else record.model_dump(mode="json")


def records(store: Any, run_id: str) -> list[dict[str, Any]]:
    return [as_dict(r) for r in usage_module().read_records(store, run_id)]


def shown(store: Any, run_id: str) -> dict[str, Any]:
    """The breakdown as a caller would receive it: it must be JSON."""
    return json.loads(json.dumps(usage_module().breakdown(store, run_id)))


def fake_claude(monkeypatch: Any, usage: dict[str, int] | None) -> list[list[str]]:
    """Replace only the claude process: a valid coder reply with the given usage block.

    None leaves the usage key out of the CLI envelope. Nothing else in the process is patched.
    """
    from kernel.standalone_agent.ba import claude_host

    reply = {
        "output": {build.PAYLOAD_KEY[build.CODER]: [build.TARGET],
                   build.EVIDENCE_KEY[build.CODER]: dict(build.UNOBSERVED),
                   "consumed_tests": [build.SUPPLIED]},
        "contents": {build.TARGET: f"# {build.AC_ID}\ndef availability(stock):\n    return 'x'\n"},
    }
    envelope: dict[str, Any] = {
        "type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
        "modelUsage": {MODEL: {}}, "result": json.dumps(reply)}
    if usage is not None:
        envelope["usage"] = usage
    calls: list[list[str]] = []

    def run(argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, json.dumps(envelope), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    return calls


def run_live_step(folder: Path, install_root: Path, store: Any, provider: str) -> Any:
    """Run the implement step of gr-build-0301 through the route-graph runtime."""
    from kernel.graphs import runtime

    workspace = build.build_workspace(folder, build.CODER)
    fields = build.assignment(build.CODER)
    goal = fields.pop("goal")
    fields["limits"] = {**fields["limits"], "tokens": 400_000}
    settings = runtime.StepSettings(
        allowance_tokens=10_000_000, provider=provider, model_tier="t", overhead_tokens=0)
    return runtime.run_model_step_once(
        runtime.ModelStep("implement", ("request",), fields), {"request": goal},
        settings=settings, run_store=store, run_id=BUILD, workspace=workspace,
        install_root=install_root, output_dir=workspace / "results")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [test-writer]: Support of the red-first usage-record tests. (#DK-900c-1)
# ====================================================================
