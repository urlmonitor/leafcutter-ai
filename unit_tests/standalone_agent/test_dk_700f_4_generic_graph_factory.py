"""DK-700f-4: one generic graph factory around the shared runner (zero-hook parity, private
candidate, publish-once/atomic, no per-role graph code).

Red-first: kernel/standalone_agent/graph/factory.py does not exist yet. The API under test is pinned in
unit_tests/standalone_agent/_graph_support.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from ._graph_support import (
    BASE_RIGHTS, POST, build_graph, count_calls, fresh_workspace, hook_registry,
    direct_control_then_require_graph, install_root, phases, read_assignment, refused_message, run_direct, run_graph,
    snapshot,
)

pytestmark = pytest.mark.shared_layout_reader


def test_zero_hook_graph_event_sequence_matches_direct_run(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4
    # angle: criterion
    """Zero hooks: configure(hooks=[]), one provider call, validate, publish once, and the
    published bytes equal the direct run_assignment path for the same curated input."""
    root = install_root(shared_reference_layout)
    graph_ws, direct_ws = fresh_workspace(tmp_path, "graph"), fresh_workspace(tmp_path, "direct")
    run_direct(root, direct_ws)

    counts = count_calls(monkeypatch)
    graph = build_graph(root, {})
    assert graph.hooks == []
    run = run_graph(graph, graph_ws)

    assert phases(run) == ["configure", "provider-call", "validate", "publish"]
    assert all(event["hook_id"] is None for event in run.events)
    assert counts == {"provider": 1, "publish": 1}
    assert snapshot(graph_ws / "results") == snapshot(direct_ws / "direct")
    assert snapshot(graph_ws / "results")


def test_zero_hook_graph_disposition_and_batch_match_direct_run(shared_reference_layout, tmp_path):
    # covers: DK-700f-4
    # angle: criterion
    """Disposition and the published proposal batch equal the direct run (DK-700f-1 parity)."""
    from kernel.contracts.capability import CapabilityResult
    from kernel.contracts.work import CapabilityInvocation

    root = install_root(shared_reference_layout)
    graph_ws, direct_ws = fresh_workspace(tmp_path, "graph"), fresh_workspace(tmp_path, "direct")
    direct_invocation, direct_result = run_direct(root, direct_ws)

    run = run_graph(build_graph(root, {}), graph_ws)

    assert run.disposition == "accepted"
    assert type(run.invocation) is CapabilityInvocation and type(run.result) is CapabilityResult
    assert run.invocation.input_fingerprint == direct_invocation.input_fingerprint
    assert run.result.status == direct_result.status
    assert run.result.output_payload == direct_result.output_payload
    assert sorted(run.result.output_payload["files"]) == sorted(snapshot(graph_ws / "results"))
    assert snapshot(graph_ws / "results") == snapshot(direct_ws / "direct")


def test_guards_inspect_private_candidate_before_publication(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4
    # angle: criterion
    """A post-validation check sees the runner's candidate while nothing is externally visible
    yet; only afterwards does the one publication happen."""
    from kernel.standalone_agent.graph.hooks import TrustedHook

    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    out = workspace / "results"
    seen: dict[str, object] = {}

    def inspect(ctx) -> None:
        seen["candidate_files"] = list((ctx.candidate.output_payload or {}).get("files") or [])
        seen["visible_when_inspected"] = snapshot(out)
        seen["publishes_so_far"] = counts["publish"]

    counts = count_calls(monkeypatch)
    registry = {POST: TrustedHook(phase="post-validator", func=inspect, right="register-trusted-hook")}
    run = run_graph(build_graph(root, registry, hooks=[POST], caller=("run-specialist", "register-trusted-hook"),
                                grant=("run-specialist", "register-trusted-hook")), workspace)

    assert seen["candidate_files"], "the guard must receive the candidate result"
    assert seen["visible_when_inspected"] == {}, "nothing may be externally visible before guards ran"
    assert seen["publishes_so_far"] == 0
    assert counts["publish"] == 1
    assert sorted(seen["candidate_files"]) == sorted(snapshot(out))
    order = phases(run)
    assert order.index("post-validator") < order.index("validate") < order.index("publish")


def test_rejected_candidate_publishes_zero_accepted_once_and_publish_is_atomic(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4
    # angle: discrimination
    """Rejected candidate: zero publications and an untouched location. Accepted candidate
    (control row, same hook, not rejecting): exactly one. Injected failure on the second file
    of the real batch writer: the location stays byte-identical to before."""
    from kernel.standalone_agent import output
    from kernel.standalone_agent.errors import OutputRejectedError

    root = install_root(shared_reference_layout)
    rights = ("run-specialist", "register-trusted-hook")

    counts = direct_control_then_require_graph(root, tmp_path, monkeypatch)
    rejected_ws = fresh_workspace(tmp_path, "rejected")
    rejecting = build_graph(root, hook_registry([], reject_post=True), hooks=[POST], caller=rights, grant=rights)
    rejected = run_graph(rejecting, rejected_ws)
    assert rejected.disposition == "rejected"
    assert "publish" not in phases(rejected)
    assert counts == {"provider": 1, "publish": 0}
    assert snapshot(rejected_ws / "results") == {}

    accepted_ws = fresh_workspace(tmp_path, "accepted")
    counts["provider"] = counts["publish"] = 0
    accepting = build_graph(root, hook_registry([]), hooks=[POST], caller=rights, grant=rights)
    accepted = run_graph(accepting, accepted_ws)
    assert accepted.disposition == "accepted"
    assert counts == {"provider": 1, "publish": 1}
    assert len(snapshot(accepted_ws / "results")) == 2

    # Wrong version "the gate always allows": a hook id that is not in the trusted registry is
    # refused while configuring, so the control-counted provider and publisher stay at zero.
    counts["provider"] = counts["publish"] = 0
    reason = refused_message(root, hook_registry([]), hooks=["prenode.unregistered-xyz"], caller=rights, grant=rights)
    assert "prenode.unregistered-xyz" in reason
    assert counts == {"provider": 0, "publish": 0}

    # Wrong version "drop the atomic publish condition": the same all-or-nothing rule holds for the
    # injected specialist's own publication. Control row first (nothing interrupted: both files
    # appear), then an interruption on the second file must roll the first one back.
    fake = "fake-specialist@1"
    batch = {"fake-a.yaml": "id: FAKE-A\n", "fake-b.yaml": "id: FAKE-B\n"}
    injected = {fake: lambda ctx: dict(batch)}
    clean_ws = fresh_workspace(tmp_path, "fake-clean")
    clean = run_graph(build_graph(root, {}, role=fake, injected=injected), clean_ws)
    assert clean.disposition == "accepted"
    assert sorted(snapshot(clean_ws / "results")) == sorted(batch)

    fake_ws = fresh_workspace(tmp_path, "fake-atomic")
    fake_before = snapshot(fake_ws / "results")
    true_link, fake_linked = output.os.link, []

    def fake_interrupted_link(src, dst, *args, **kwargs):
        if Path(dst).parent.name != "results":
            return true_link(src, dst, *args, **kwargs)
        if fake_linked:
            raise OSError("fake second publication interrupted")
        true_link(src, dst, *args, **kwargs)
        fake_linked.append(dst)

    with monkeypatch.context() as local:
        local.setattr(output.os, "link", fake_interrupted_link)
        with pytest.raises(OutputRejectedError, match="fake second publication interrupted"):
            run_graph(build_graph(root, {}, role=fake, injected=injected), fake_ws)
    assert len(fake_linked) == 1, "the interruption must hit after exactly one file was published"
    assert snapshot(fake_ws / "results") == fake_before, "a half-published batch must be rolled back"

    atomic_ws = fresh_workspace(tmp_path, "atomic")
    before = snapshot(atomic_ws / "results")
    real_link, linked = output.os.link, []

    def interrupted_link(src, dst, *args, **kwargs):
        if Path(dst).parent != atomic_ws / "results":
            return real_link(src, dst, *args, **kwargs)
        if linked:
            raise OSError("second publication interrupted")
        real_link(src, dst, *args, **kwargs)
        linked.append(dst)

    monkeypatch.setattr(output.os, "link", interrupted_link)
    with pytest.raises(OutputRejectedError, match="second publication interrupted"):
        run_graph(build_graph(root, {}), atomic_ws)
    assert len(linked) == 1
    assert snapshot(atomic_ws / "results") == before


def test_factory_is_the_only_graph_builder_across_roles(shared_reference_layout, tmp_path):
    # covers: DK-700f-4
    # angle: criterion
    """Several roles go through the one factory with the same graph shape, and the graph modules
    hold no role-specific code (no module named per role, no role id literal in the code)."""
    import json

    from kernel.standalone_agent.graph import factory as graph_module
    from kernel.standalone_agent.graph import hooks as graph_hooks

    root = install_root(shared_reference_layout)
    roles = sorted(json.loads((root / "role_catalog.json").read_text(encoding="utf-8"))["roles"])
    assert len(roles) >= 3
    graphs = [build_graph(root, {}, role=role) for role in roles[:3]]
    graphs.append(build_graph(root, {}, role="fake-specialist@1",
                              injected={"fake-specialist@1": lambda ctx: {"fake.yaml": "id: X\n"}}))

    assert len({type(g) for g in graphs}) == 1
    assert len({tuple(g.node_names) for g in graphs}) == 1
    assert [g.role for g in graphs][:3] == roles[:3]

    graph_dir = Path(graph_module.__file__).parent
    assert not [p.name for p in graph_dir.glob("*.py") if p.stem not in ("__init__", "factory", "hooks")]
    for module in (graph_module, graph_hooks):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        literals = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        assert not (literals & set(roles)), f"{module.__name__} hard-codes a role id"


def test_graph_factory_runs_against_installed_catalog_end_to_end(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4
    # angle: reachability
    """Entry point: build_specialist_graph(role, install_root=<deployed .leafcutter>) with
    config=None, so the installed catalog supplies the configuration; the run's published files
    are consumed to prove the control flow reached publish exactly once."""
    from kernel.standalone_agent.graph.factory import build_specialist_graph

    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    counts = count_calls(monkeypatch)

    graph = build_specialist_graph("business-analyst", install_root=root, registry={},
                                   caller_rights=frozenset(BASE_RIGHTS), grant=frozenset(BASE_RIGHTS))
    run = graph.run(read_assignment(workspace), workspace=workspace, output_dir=workspace / "results",
                    provider="scripted")

    assert run.disposition == "accepted"
    assert [e["phase"] for e in run.events][0] == "configure"
    assert phases(run) == ["configure", "provider-call", "validate", "publish"]
    assert phases(run).count("provider-call") == 1 and phases(run).count("publish") == 1
    assert counts == {"provider": 1, "publish": 1}
    for name in run.result.output_payload["files"]:
        assert (workspace / "results" / name).is_file()


def test_publish_writes_batch_to_real_location_and_reads_back(shared_reference_layout, tmp_path):
    # covers: DK-700f-4
    # angle: real_artifact
    """The graph writes the batch to a real directory; the bytes read back equal the direct run's
    and each file parses with the real YAML loader as an AC record."""
    root = install_root(shared_reference_layout)
    graph_ws, direct_ws = fresh_workspace(tmp_path, "graph"), fresh_workspace(tmp_path, "direct")
    run_direct(root, direct_ws)

    run = run_graph(build_graph(root, {}), graph_ws)

    published = snapshot(graph_ws / "results")
    assert sorted(published) == sorted(run.result.output_payload["files"]) and len(published) == 2
    assert published == snapshot(direct_ws / "direct")
    for name, data in published.items():
        record = yaml.safe_load(data.decode("utf-8"))
        assert isinstance(record, dict) and record.get("id")
        assert name.endswith(".yaml")
