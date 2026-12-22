"""DK-700f-4-i: the generic graph's baseline cases run offline with the scripted provider --
no live host, no Jev evaluator, no semantic evaluation, no credentials, zero external calls,
zero tokens and zero cost. Red-first: kernel/standalone_agent/graph/factory.py does not exist yet."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from ._graph_support import (
    ROOT, build_graph, count_calls, fresh_workspace, install_root, phases, run_graph,
)

pytestmark = pytest.mark.shared_layout_reader

CREDENTIAL_VARS = (
    "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY",
)


def test_baseline_has_no_live_host_jev_or_semantic_dependency(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-i
    # angle: criterion
    """Fresh interpreter: Jev / semantic-evaluation / Codex modules are blocked at import, the live
    Claude host entry is replaced by a tripwire, and the baseline case still completes through the
    graph factory without touching any of them."""
    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    script = textwrap.dedent(f"""
        import importlib.abc, json, sys
        from pathlib import Path

        BLOCKED = ("jev", "semantic", "codex")

        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if any(part in name.lower() for part in BLOCKED):
                    raise ImportError("blocked live/semantic dependency: " + name)
                return None

        sys.meta_path.insert(0, Block())
        from kernel.standalone_agent.ba import claude_host
        calls = []
        claude_host.run_claude = lambda *a, **k: calls.append(1)
        from kernel.standalone_agent.graph import hooks as graph_hooks
        from kernel.standalone_agent.graph.factory import build_specialist_graph
        graph = build_specialist_graph("business-analyst", install_root=Path(r"{root}"), registry={{}},
                                       caller_rights=frozenset({{"run-specialist"}}),
                                       grant=frozenset({{"run-specialist"}}))
        ws = Path(r"{workspace}")
        run = graph.run(json.loads((ws / "assignment.json").read_text("utf-8")), workspace=ws,
                        output_dir=ws / "results", provider="scripted")
        assert run.disposition == "accepted", run.disposition
        assert not calls, "live host entry was called"
        loaded = [m for m in sys.modules if any(b in m.lower() for b in BLOCKED)]
        assert not loaded, loaded
        print("BASELINE_OFFLINE_OK")
    """)
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "BASELINE_OFFLINE_OK" in done.stdout


def test_baseline_uses_no_credentials_and_zero_external_calls(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4-i
    # angle: criterion
    """With every provider credential unset and process, network and URL entry points replaced by
    counters that fail the call, the baseline case completes with zero external calls."""
    import socket
    import urllib.request

    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    for name in CREDENTIAL_VARS:
        monkeypatch.delenv(name, raising=False)
    external: list[str] = []

    def tripwire(kind):
        def blocked(*args, **kwargs):
            external.append(kind)
            raise AssertionError(f"external call attempted: {kind}")
        return blocked

    monkeypatch.setattr(subprocess, "Popen", tripwire("subprocess.Popen"))
    monkeypatch.setattr(subprocess, "run", tripwire("subprocess.run"))
    monkeypatch.setattr(socket.socket, "connect", tripwire("socket.connect"))
    monkeypatch.setattr(urllib.request, "urlopen", tripwire("urlopen"))
    assert not [v for v in CREDENTIAL_VARS if os.environ.get(v)]

    run = run_graph(build_graph(root, {}), workspace)

    assert run.disposition == "accepted"
    assert external == []
    assert (workspace / "results").is_dir()


def test_baseline_round_reports_zero_tokens_and_zero_cost(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-i
    # angle: criterion
    """Every usage record of the round is an explicit zero (0 tokens, 0.0 cost), never None."""
    root = install_root(shared_reference_layout)
    run = run_graph(build_graph(root, {}), fresh_workspace(tmp_path))

    usage = run.result.usage
    assert len(usage) == 1
    for record in usage:
        assert record.input_tokens == 0 and record.input_tokens is not None
        assert record.output_tokens == 0 and record.output_tokens is not None
        assert record.cost_usd == 0.0 and record.cost_usd is not None


def test_baseline_runs_through_graph_factory_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4-i
    # angle: reachability
    """Entry point: the real factory plus the scripted provider; the one provider call and one
    publish are counted on the real runner/writer, and the published files are consumed."""
    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    counts = count_calls(monkeypatch)

    run = run_graph(build_graph(root, {}), workspace)

    assert run.disposition == "accepted"
    assert phases(run) == ["configure", "provider-call", "validate", "publish"]
    assert counts == {"provider": 1, "publish": 1}
    assert run.result.diagnostics["provider"] == "scripted"
    for name in run.result.output_payload["files"]:
        assert (workspace / "results" / name).is_file()
