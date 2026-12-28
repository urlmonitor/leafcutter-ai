"""
MODULE: kernel.standalone_agent.graph_node
GOAL: Drive the same single-specialist run through a thin, one-node LangGraph graph, so an
    automated-flow caller gets back exactly the validated result a direct run would produce —
    with no second, graph-only contract and no logic the direct path does not already have.
BUSINESS CONTEXT: DK-700f-1 / DK-700f (ADR-083 Decision 5). The CLI, the evaluation harness
    and this thin graph node all call the same kernel.standalone_agent.runner.run_assignment
    entry point; on identical recorded input the graph-driven run and the direct run agree on
    the validated output, and the graph surface holds no private contract of its own beyond
    the one shared library entry.
ARCHITECTURE: build_agent_graph() compiles a one-node StateGraph whose only node calls
    run_assignment() and stores the resulting CapabilityInvocation/CapabilityResult on the
    graph state unchanged. run_via_graph_node() is the thin convenience wrapper tests and any
    future automated-flow caller use instead of driving the compiled graph by hand. This
    module ships with the consumer install. Only callers that import this module need
    the dependencies in requirements-standalone-graph.txt. The direct CLI imports the
    standalone runner independently.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from kernel.contracts.capability import CapabilityResult, RequestedModel
from kernel.contracts.work import CapabilityInvocation
from kernel.standalone_agent.providers import Allowance
from kernel.standalone_agent.runner import run_assignment


class _GraphState(TypedDict):
    """The one-node graph's state: the run's inputs plus the typed outputs it produces."""

    assignment: dict[str, Any]
    workspace: str
    install_root: str
    output_dir: str
    provider: str
    allowance: NotRequired[Allowance | None]
    model: NotRequired[RequestedModel | None]
    invocation: NotRequired[CapabilityInvocation]
    result: NotRequired[CapabilityResult]


def _run_specialist_node(state: _GraphState) -> dict[str, Any]:
    """Call the exact same library entry the direct path and the CLI use.

    Args:
        state: The graph state carrying this run's assignment and run parameters.

    Returns:
        dict[str, Any]: A state update naming the invocation and result run_assignment
            returned — the same kernel.contracts types, never a graph-only shape.
    """
    invocation, result = run_assignment(
        state["assignment"], workspace=Path(state["workspace"]),
        install_root=Path(state["install_root"]), output_dir=Path(state["output_dir"]),
        provider=state["provider"], allowance=state.get("allowance"),
        model=state.get("model"),
    )
    return {"invocation": invocation, "result": result}


def build_agent_graph() -> CompiledStateGraph:
    """Compile the one-node graph used by the thin automated-flow surface.

    Returns:
        CompiledStateGraph: A compiled LangGraph graph whose single node runs the same
            ``run_assignment`` entry point the direct path and the CLI use. Its final state
            carries the same ``CapabilityInvocation``/``CapabilityResult`` instances that
            entry point returns — no private, graph-only contract.
    """
    graph = StateGraph(_GraphState)
    graph.add_node("run_specialist", _run_specialist_node)
    graph.add_edge(START, "run_specialist")
    graph.add_edge("run_specialist", END)
    return graph.compile()


def run_via_graph_node(
    assignment: dict[str, object], *, workspace: Path, install_root: Path,
    output_dir: Path, provider: str = "scripted", allowance: Allowance | None = None,
    model: RequestedModel | None = None,
) -> tuple[CapabilityInvocation, CapabilityResult]:
    """Run one specialist through the thin one-node graph instead of directly.

    Args:
        assignment: The parsed outer assignment, identical to run_assignment's own.
        workspace: The consumer workspace root the run is confined to.
        install_root: The deployed .leafcutter install root (schemas, agent definitions).
        output_dir: The directory the run is permitted to write validated proposals into.
        provider: The selected backend ('scripted' is the only one this build runs).
        allowance: The caller's limit on the complete prompt; None checks nothing.
        model: The model a live provider is asked for; None asks for none.

    Returns:
        tuple[CapabilityInvocation, CapabilityResult]: The same validated invocation and
            completed result run_assignment would return directly for this input.

    Raises:
        AdmissionError: If the assignment, role or a required prerequisite is invalid.
        ProviderUnavailableError: If the selected provider cannot run.
        OutputRejectedError: If the output destination or a proposed file is invalid.
        ContextAllowanceExceeded: If the complete prompt is over `allowance`.
    """
    final_state = build_agent_graph().invoke({
        "assignment": assignment, "workspace": str(workspace),
        "install_root": str(install_root), "output_dir": str(output_dir),
        "provider": provider, "allowance": allowance, "model": model,
    })
    return final_state["invocation"], final_state["result"]


# DECISION HISTORY
# ================================================================================
# - 2026-12-21 10:00 [python-coder]: Added the thin one-node LangGraph wrapper around
#   run_assignment so a graph-driven run returns the exact same validated contract as the
#   direct run, with no private graph-only shape. Ships with the consumer install, but its
#   LangGraph dependency is opt-in via requirements-standalone-graph.txt, so the base
#   installed CLI stays free of any scheduler/graph-service dependency.
#   (#DK-700f-1/graph-node-parity)
# - 2026-12-28 [python-coder]: A caller's model choice is passed on too. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-25 [python-coder]: A caller's allowance is passed to run_assignment. (#DK-900b-2-i)
