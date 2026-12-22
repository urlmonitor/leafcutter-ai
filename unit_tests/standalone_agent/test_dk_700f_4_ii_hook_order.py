"""DK-700f-4-ii: hooks fire in declared phase order around the single provider call, for the real
catalog role and a distinct injected fake role that is never admitted as a CLI role.
Red-first: kernel/standalone_agent/graph/ (factory.py, hooks.py) does not exist yet."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from ._graph_support import (
    ALL_RIGHTS, PRE, PREP, POST, build_graph, count_calls, direct_control_then_require_graph,
    fresh_workspace, hook_registry, install_root, phases, refused_message, run_graph,
)

pytestmark = pytest.mark.shared_layout_reader

FAKE = "fake-specialist@1"
ORDER = ["configure", "preparation", "pre-node", "provider-call", "post-validator", "validate", "publish"]


def _fake_specialist(calls: list[int]):
    def specialist(ctx) -> dict[str, str]:
        calls.append(1)
        return {"fake-proposal.yaml": "id: FAKE-1\n"}
    return specialist


def test_hooks_fire_in_declared_phase_order_around_single_provider_call(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-ii
    # angle: discrimination
    """Trace order is preparation, pre-node, one provider call, post-validator, validate, publish.
    The hooks' own call log must agree with the trace (the trace is not decoration), a second
    same-phase hook keeps its declared relative order, and provider/publish are counted once."""
    root = install_root(shared_reference_layout)
    log: list[str] = []
    counts = direct_control_then_require_graph(root, tmp_path, monkeypatch)
    registry = hook_registry(log)

    run = run_graph(build_graph(root, registry, hooks=[PREP, PRE, POST], caller=ALL_RIGHTS, grant=ALL_RIGHTS),
                    fresh_workspace(tmp_path))

    assert phases(run) == ORDER
    assert [e["hook_id"] for e in run.events] == [None, PREP, PRE, None, POST, None, None]
    assert log == [PREP, PRE, POST]
    assert counts == {"provider": 1, "publish": 1}
    assert phases(run).count("provider-call") == 1

    from kernel.standalone_agent.graph.hooks import TrustedHook
    second = "prenode.second-pin"
    log2: list[str] = []
    registry2 = hook_registry(log2)
    registry2[second] = TrustedHook(phase="pre-node", func=lambda ctx: log2.append(second), right="register-trusted-hook")
    run2 = run_graph(build_graph(root, registry2, hooks=[PRE, second], caller=ALL_RIGHTS, grant=ALL_RIGHTS),
                     fresh_workspace(tmp_path, "second"))
    assert [e["hook_id"] for e in run2.events if e["phase"] == "pre-node"] == [PRE, second]
    assert phases(run2).index("pre-node") < phases(run2).index("provider-call")

    # Wrong version "drop the phase ordering condition": a declaration listed out of phase order
    # must still be admitted grouped by phase (declared order kept inside a phase), and run so.
    scrambled = build_graph(root, registry2, hooks=[POST, PRE, second, PREP], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert scrambled.hooks == [PREP, PRE, second, POST]
    log3: list[str] = []
    registry3 = hook_registry(log3)
    registry3[second] = TrustedHook(phase="pre-node", func=lambda ctx: log3.append(second), right="register-trusted-hook")
    run3 = run_graph(build_graph(root, registry3, hooks=[POST, PRE, second, PREP], caller=ALL_RIGHTS, grant=ALL_RIGHTS),
                     fresh_workspace(tmp_path, "scrambled"))
    assert [e["hook_id"] for e in run3.events] == [None, PREP, PRE, second, None, POST, None, None]
    assert log3 == [PREP, PRE, second, POST]

    # Wrong version "the gate always allows": an unregistered hook id is refused at configure time,
    # naming the id, and the provider and the publisher are never reached for it.
    counts["provider"] = counts["publish"] = 0
    unknown = "prenode.unregistered-xyz"
    reason = refused_message(root, hook_registry([]), hooks=[PRE, unknown], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert unknown in reason and ("registry" in reason or "resolve" in reason)
    assert counts == {"provider": 0, "publish": 0}


def test_hook_order_is_identical_for_real_and_injected_fake_role(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-ii
    # angle: criterion
    """The identical hook declaration yields the identical phase trace for the catalog role
    business-analyst and for the injected fake-specialist@1."""
    root = install_root(shared_reference_layout)
    hooks = [PREP, PRE, POST]
    real = run_graph(build_graph(root, hook_registry([]), hooks=hooks, caller=ALL_RIGHTS, grant=ALL_RIGHTS),
                     fresh_workspace(tmp_path, "real"))
    fake_calls: list[int] = []
    fake_graph = build_graph(root, hook_registry([]), role=FAKE, hooks=hooks, caller=ALL_RIGHTS, grant=ALL_RIGHTS,
                             injected={FAKE: _fake_specialist(fake_calls)})
    fake = run_graph(fake_graph, fresh_workspace(tmp_path, "fake"))

    assert phases(real) == ORDER
    assert phases(fake) == phases(real)
    assert [e["hook_id"] for e in fake.events] == [e["hook_id"] for e in real.events]
    assert fake_calls == [1]
    assert fake.disposition == "accepted"


def test_injected_fake_role_is_never_admitted_as_cli_role(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-ii
    # angle: criterion
    """Even after a graph was built around the fake role, it is in neither the installed catalog
    nor the runner's supported roles, and the installed launcher refuses it as an unknown role."""
    from kernel.standalone_agent import runner

    root = install_root(shared_reference_layout)
    build_graph(root, hook_registry([]), role=FAKE, injected={FAKE: _fake_specialist([])})

    catalog = json.loads((root / "role_catalog.json").read_text(encoding="utf-8"))
    assert FAKE not in catalog["roles"]
    assert FAKE not in runner.SUPPORTED_ROLES

    workspace = fresh_workspace(tmp_path)
    launcher = root / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT", "HOME", "USERPROFILE"}}
    env["PATH"] = os.pathsep.join([str(launcher.parent), os.path.dirname(sys.executable), env.get("PATH", "")])
    env["PYTHONUTF8"] = "1"
    done = subprocess.run(
        [str(launcher), "agent", "run", FAKE, "--provider", "scripted", "--input", "assignment.json",
         "--output", "results"], cwd=workspace, env=env, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 2, (done.stdout, done.stderr)
    assert not (workspace / "results").exists()


def test_hook_graph_runs_through_factory_with_trusted_registry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4-ii
    # angle: reachability
    """Entry point: the factory with a trusted registry and the three hooks. The hooks' side effects
    are consumed (their call log), and the provider/publish counts are taken on the real runner."""
    root = install_root(shared_reference_layout)
    log: list[str] = []
    counts = count_calls(monkeypatch)
    workspace = fresh_workspace(tmp_path)

    run = run_graph(build_graph(root, hook_registry(log), hooks=[PREP, PRE, POST], caller=ALL_RIGHTS,
                                grant=ALL_RIGHTS), workspace)

    assert phases(run) == ORDER and log == [PREP, PRE, POST]
    assert counts == {"provider": 1, "publish": 1}
    for name in run.result.output_payload["files"]:
        assert (workspace / "results" / name).is_file()
