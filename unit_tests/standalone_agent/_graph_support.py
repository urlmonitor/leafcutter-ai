"""Shared helpers for the DK-700f-4 generic graph factory tests (not a test module).

THE CONTRACT THE TESTS PIN (names the coder must provide; ADR-083 Decision 5, DK-700f-4):

kernel/standalone_agent/graph/hooks.py
    PHASES = ("preparation", "pre-node", "post-validator")  -- declared hook phase order
    TrustedHook(phase, func, right="register-trusted-hook")  -- one registry entry; ``func(ctx)``
    HookContext  -- ``role``, ``assignment``, ``output_dir`` (Path), ``candidate`` (the shared runner's
        private CapabilityResult, None before the provider call)
    HookRejection(Exception)  -- a post-validator raises it to reject the candidate
    GraphConfiguration(hooks=[...], disable=[...])  -- the caller's declared configuration
    GraphConfigurationError(AdmissionError)  -- raised at configure time, before any provider call;
        its message names every offending hook id and the cause (one pass)

kernel/standalone_agent/graph/factory.py
    build_specialist_graph(role, *, install_root, registry, caller_rights, grant, config=None,
        mandatory_hooks=(), injected_specialists=None) -> SpecialistGraph
        config=None reads the role's ordered ``hooks`` from the installed role_catalog.json.
    SpecialistGraph: .role, .hooks (ordered hook ids), .prerequisites, .retry, .node_names,
        .run(assignment, *, workspace, output_dir, provider="scripted") -> GraphRun
    GraphRun: .invocation, .result, .events (list of {"phase": str, "hook_id": str | None}),
        .disposition ("accepted" | "rejected")
    Event phases: configure, preparation, pre-node, provider-call, post-validator, validate, publish.
    The provider call goes through ``kernel.standalone_agent.runner.run_provider`` and the one
    publication through ``kernel.standalone_agent.output.write_batch`` (looked up at call time).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent" / "consumer"

RIGHT = "register-trusted-hook"
BASE_RIGHTS = ("run-specialist",)
ALL_RIGHTS = ("run-specialist", RIGHT)
PREP = "prep.load-approved-context"
PRE = "prenode.pin-snapshot-base"
POST = "postvalidator.assert-scope"


def install_root(shared_reference_layout) -> Path:
    return Path(shared_reference_layout) / ".leafcutter"


def fresh_workspace(tmp_path: Path, name: str = "consumer") -> Path:
    return shutil.copytree(FIXTURE, tmp_path / name)


def read_assignment(workspace: Path) -> dict:
    return json.loads((workspace / "assignment.json").read_text(encoding="utf-8"))


def phases(run) -> list[str]:
    return [event["phase"] for event in run.events]


def snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {p.name: p.read_bytes() for p in sorted(directory.iterdir())}


def hook_registry(log: list[str], *, reject_post: bool = False) -> dict:
    """Three trusted hooks (ids from the ba-lint-subgraph sgc-hook-order case) that log calls."""
    from kernel.standalone_agent.graph.hooks import HookRejection, TrustedHook

    def logging_hook(hook_id: str, *, reject: bool = False):
        def func(ctx) -> None:
            log.append(hook_id)
            if reject:
                raise HookRejection(f"{hook_id} rejected the candidate")
        return func

    return {
        PREP: TrustedHook(phase="preparation", func=logging_hook(PREP), right=RIGHT),
        PRE: TrustedHook(phase="pre-node", func=logging_hook(PRE), right=RIGHT),
        POST: TrustedHook(phase="post-validator", func=logging_hook(POST, reject=reject_post),
                          right=RIGHT),
    }


def build_graph(root: Path, registry: dict, *, role: str = "business-analyst", hooks=(),
                caller=BASE_RIGHTS, grant=BASE_RIGHTS, disable=(), mandatory=(), injected=None):
    from kernel.standalone_agent.graph.factory import build_specialist_graph
    from kernel.standalone_agent.graph.hooks import GraphConfiguration

    return build_specialist_graph(
        role, install_root=root, registry=registry, caller_rights=frozenset(caller),
        grant=frozenset(grant), config=GraphConfiguration(hooks=list(hooks), disable=list(disable)),
        mandatory_hooks=tuple(mandatory), injected_specialists=injected,
    )


def run_graph(graph, workspace: Path, output: str = "results", provider: str = "scripted"):
    """Run the graph once. A missing stage of the shared runner (an import, name or attribute
    lookup failing inside the run) is reported as an assertion about the contract, never as a bare
    lookup error, so a half-reverted code base fails a test by assertion rather than by absence."""
    try:
        return graph.run(read_assignment(workspace), workspace=workspace,
                         output_dir=workspace / output, provider=provider)
    except (ImportError, AttributeError, NameError) as exc:
        raise AssertionError(
            f"the graph could not reach the shared runner's stages: {type(exc).__name__}: {exc}") from None


def refused_message(root: Path, registry: dict, **kwargs) -> str:
    """Build a graph that must be refused; return the lower-cased refusal message.

    The refusal must be the clean GraphConfigurationError. Admission (no error) and any other
    exception (a gate that was skipped and let a later lookup fail) are both reported as an
    assertion, so a gate that always allows can never look like a refusal."""
    from kernel.standalone_agent.graph.hooks import GraphConfigurationError

    try:
        build_graph(root, registry, **kwargs)
    except GraphConfigurationError as exc:
        return str(exc).lower()
    except Exception as exc:  # noqa: BLE001 - any other failure means the gate did not refuse cleanly
        raise AssertionError(f"{kwargs!r} was not refused by the gate: {type(exc).__name__}: {exc}") from None
    raise AssertionError(f"{kwargs!r} was admitted; the gate must refuse it")


def run_direct(root: Path, workspace: Path, output: str = "direct"):
    from kernel.standalone_agent.runner import run_assignment

    return run_assignment(read_assignment(workspace), workspace=workspace, install_root=root,
                          output_dir=workspace / output, provider="scripted")


def count_calls(monkeypatch) -> dict[str, int]:
    """Count real provider calls and real publications while still running the real code."""
    from kernel.standalone_agent import output, runner

    counts = {"provider": 0, "publish": 0}
    real_provider, real_write = runner.run_provider, output.write_batch

    def counting_provider(*args, **kwargs):
        counts["provider"] += 1
        return real_provider(*args, **kwargs)

    def counting_write(*args, **kwargs):
        counts["publish"] += 1
        return real_write(*args, **kwargs)

    monkeypatch.setattr(runner, "run_provider", counting_provider)
    monkeypatch.setattr(output, "write_batch", counting_write)
    return counts


def direct_control_then_require_graph(root: Path, tmp_path: Path, monkeypatch) -> dict[str, int]:
    """Wrong-version tests first run the EXISTING direct path (the control row: one provider call,
    one publication, observed on the real runner and writer), then require the graph API.

    The control run reaches code that exists today, so a missing graph module surfaces as an
    explicit assertion about the unimplemented factory rather than an import error raised before
    any code ran. Returns the live counters, reset to zero for the graph run that follows.
    """
    counts = count_calls(monkeypatch)
    run_direct(root, fresh_workspace(tmp_path, "control"))
    assert counts == {"provider": 1, "publish": 1}, "control row: the direct path must call once and publish once"
    try:
        from kernel.standalone_agent.graph import factory, hooks  # noqa: F401
    except ImportError as exc:
        raise AssertionError(f"DK-700f-4 generic graph factory is not implemented yet: {exc}") from None
    counts["provider"] = counts["publish"] = 0
    return counts
