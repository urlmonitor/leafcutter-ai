"""Check DK-700f-1 through the real compiled graph and the direct runner.

ADR-083 requires a shared invocation and result contract. Compare the validated
payload and published YAML bytes. Interrupt the second file publication inside
the real batch writer to test rollback and retry without replacing the writer.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent" / "consumer"
pytestmark = pytest.mark.shared_layout_reader


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _install_root(shared_reference_layout) -> Path:
    return Path(shared_reference_layout) / ".leafcutter"


def test_graph_node_matches_direct_run_with_no_private_contract(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700f-1
    # angle: criterion
    """Given the same recorded assignment input, driving it through the thin graph node
    instead of directly must return a validated result that matches the direct run's
    validated result exactly -- same status, same output payload, same published file
    bytes on disk -- and the graph node's own invocation/result objects must be the SAME
    kernel types the direct path returns (no second, private contract)."""
    from kernel.contracts.capability import CapabilityResult
    from kernel.contracts.work import CapabilityInvocation
    from kernel.standalone_agent.graph_node import run_via_graph_node
    from kernel.standalone_agent.runner import run_assignment

    install_root = _install_root(shared_reference_layout)
    direct_ws = shutil.copytree(FIXTURE, tmp_path / "direct-consumer")
    graph_ws = shutil.copytree(FIXTURE, tmp_path / "graph-consumer")
    assignment = _read(direct_ws / "assignment.json")

    direct_invocation, direct_result = run_assignment(
        assignment, workspace=direct_ws, install_root=install_root,
        output_dir=direct_ws / "results", provider="scripted",
    )
    graph_invocation, graph_result = run_via_graph_node(
        assignment, workspace=graph_ws, install_root=install_root,
        output_dir=graph_ws / "results", provider="scripted",
    )

    # No private contract: the graph surface returns the SAME kernel types, not a
    # second, graph-node-specific invocation/result shape.
    assert type(graph_invocation) is CapabilityInvocation
    assert type(graph_result) is CapabilityResult

    assert graph_invocation.input_fingerprint == direct_invocation.input_fingerprint
    assert graph_invocation.input_payload == direct_invocation.input_payload
    assert graph_result.status == direct_result.status == "completed"
    assert graph_result.output_payload == direct_result.output_payload
    assert graph_result.output_schema_id == direct_result.output_schema_id

    direct_files = {p.name: p.read_bytes() for p in (direct_ws / "results").iterdir()}
    graph_files = {p.name: p.read_bytes() for p in (graph_ws / "results").iterdir()}
    assert direct_files and direct_files == graph_files


def test_graph_node_invocation_is_reachable_and_its_result_drives_the_published_files(
    shared_reference_layout, tmp_path,
):
    # covers: DK-700f-1
    # angle: reachability
    """Drive the compiled one-node LangGraph graph directly (build_agent_graph().invoke(...))
    -- the production entry point for this behaviour, since the graph node is itself one of
    ADR-083 Decision 5's three named invocation surfaces (installed CLI / eval harness /
    thin LangGraph node), with no higher CLI wrapper yet. The returned result must be
    CONSUMED to find every published file on disk -- not merely checked for a status string
    -- proving the graph's own output actually drives downstream control flow."""
    from kernel.standalone_agent.graph_node import build_agent_graph

    install_root = _install_root(shared_reference_layout)
    workspace = shutil.copytree(FIXTURE, tmp_path / "consumer")
    assignment = _read(workspace / "assignment.json")
    output_dir = workspace / "results"

    graph = build_agent_graph()
    final_state = graph.invoke({
        "assignment": assignment, "workspace": str(workspace),
        "install_root": str(install_root), "output_dir": str(output_dir),
        "provider": "scripted",
    })
    result = final_state["result"]
    assert result.status == "completed"
    files = result.output_payload["files"]
    assert files, "a completed result must name the files it published"
    for name in files:
        published = output_dir / name
        assert published.is_file(), f"graph result named {name} but it was never written"
        assert published.read_text("utf8").strip()


def test_graph_node_replay_after_interrupted_write_does_not_repeat_the_write(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-1
    # angle: boundary
    """Interrupt the second publication, then retry with the real writer."""
    from kernel.standalone_agent import output
    from kernel.standalone_agent.errors import OutputRejectedError
    from kernel.standalone_agent.graph_node import run_via_graph_node
    from kernel.standalone_agent.runner import run_assignment

    install_root = _install_root(shared_reference_layout)
    workspace = shutil.copytree(FIXTURE, tmp_path / "consumer")
    assignment = _read(workspace / "assignment.json")
    output_dir = workspace / "results"
    direct_dir = workspace / "direct"
    run_assignment(
        assignment, workspace=workspace, install_root=install_root,
        output_dir=direct_dir, provider="scripted",
    )
    expected = {p.name: p.read_bytes() for p in direct_dir.iterdir()}
    assert len(expected) == 2

    link = output.os.link
    linked = []

    def interrupted_link(src, dst, *args, **kwargs):
        destination = Path(dst)
        if destination.parent != output_dir:
            return link(src, dst, *args, **kwargs)
        if linked:
            assert linked[0].read_bytes() == expected[linked[0].name]
            assert destination.name in expected and destination != linked[0]
            raise OSError("second publication interrupted")
        link(src, dst, *args, **kwargs)
        linked.append(destination)

    with monkeypatch.context() as patch:
        patch.setattr(output.os, "link", interrupted_link)
        with pytest.raises(OutputRejectedError, match="second publication interrupted"):
            run_via_graph_node(
                assignment, workspace=workspace, install_root=install_root,
                output_dir=output_dir, provider="scripted",
            )
    assert len(linked) == 1
    assert not output_dir.exists() or not list(output_dir.iterdir())

    invocation, result = run_via_graph_node(
        assignment, workspace=workspace, install_root=install_root,
        output_dir=output_dir, provider="scripted",
    )
    assert {p.name: p.read_bytes() for p in output_dir.iterdir()} == expected
    assert sorted(result.output_payload["files"]) == sorted(expected)
    assert result.invocation_id == invocation.id
