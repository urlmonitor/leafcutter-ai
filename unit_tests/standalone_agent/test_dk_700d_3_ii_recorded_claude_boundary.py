"""DK-700d-3-ii: recorded-boundary evidence for the Claude adapter (never live-provider proof).

The production Claude adapter runs unchanged; only the subprocess transport is replaced by a
pinned recording. The catalog-selected installed BA body carries a prompt marker, the recording
carries a response marker. No network, credentials or live host process are used, and nothing
here says anything about model quality.
"""

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import urllib.request

import pytest
import yaml

from tests.conftest import load_fixture

from ._graph_support import build_graph, run_graph

pytestmark = pytest.mark.shared_layout_mutator

ROOT = Path(__file__).resolve().parents[2]
RECORDING = "dk_700d_3_ii_recorded_claude_boundary/recorded_response.json"
RECORDING_SHA256 = "10cafd7050a8a4c8a9f19ff536a771340dcef627527f95a090c15045c718bb85"
MOCK = ROOT / "docs/product-truth/mock-data/leafcutter/ba-lint-subgraph.mock.json"
CASE = next(
    record
    for record in json.loads(MOCK.read_text("utf-8"))["entities"]["SpecialistGraphCase"]["records"]
    if record["id"] == "sgc-recorded-claude-boundary"
)
BOUNDARY = CASE["recorded_boundary"]
CREDENTIAL_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


def _recording() -> dict:
    """The pinned recording; a changed recording fails here (line endings normalised)."""
    raw = (ROOT / "tests" / "fixtures" / RECORDING).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == RECORDING_SHA256, "the pinned recording changed"
    return load_fixture(RECORDING.removesuffix(".json"))


@pytest.fixture
def marked_prompt(deployed):
    """Put the prompt marker into the catalog-selected installed BA body, then restore it."""
    roles = json.loads((deployed / "role_catalog.json").read_text("utf-8"))["roles"]
    prompt = deployed / roles["business-analyst"]["compiled_prompt"]
    original = prompt.read_bytes()
    prompt.write_bytes(original + f"\n{BOUNDARY['prompt_marker']}\n".encode())
    try:
        yield prompt
    finally:
        prompt.write_bytes(original)


@pytest.fixture
def undeclared_transport(monkeypatch):
    """Replace only the process boundary, without declaring it; count every external call."""
    from kernel.standalone_agent.ba import claude_host

    log = {"host": [], "external": []}
    response = json.dumps(_recording())

    def run(argv, **kwargs):
        if argv[0] != "/recorded/claude":
            log["external"].append("subprocess.run")
            raise AssertionError(f"external call attempted: {argv[0]}")
        system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text("utf-8")
        log["host"].append({"system": system, "kwargs": kwargs})
        return subprocess.CompletedProcess(argv, 0, response, "")

    def tripwire(kind):
        def blocked(*args, **kwargs):
            log["external"].append(kind)
            raise AssertionError(f"external call attempted: {kind}")
        return blocked

    monkeypatch.setattr(claude_host, "find_claude", lambda: "/recorded/claude")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", tripwire("subprocess.Popen"))
    monkeypatch.setattr(socket.socket, "connect", tripwire("socket.connect"))
    monkeypatch.setattr(urllib.request, "urlopen", tripwire("urlopen"))
    return log


@pytest.fixture
def transport(undeclared_transport):
    """The substituted boundary, declared as a recording for the whole test."""
    from kernel.standalone_agent.ba import claude_host

    with claude_host.recorded_transport():
        yield undeclared_transport


def _published(directory: Path) -> list[dict]:
    return [yaml.safe_load(p.read_text("utf-8")) for p in sorted(directory.glob("*.yaml"))]


def test_installed_prompt_marker_reaches_host_and_response_marker_reaches_proposal(
    deployed, workspace, marked_prompt, transport, record_property,
):
    # covers: DK-700d-3-ii
    # angle: criterion
    run = run_graph(build_graph(deployed, {}), workspace, provider="claude")

    assert run.disposition == "accepted"
    assert len(transport["host"]) == 1
    sent = transport["host"][0]
    assert sent["system"].count(BOUNDARY["host_received_marker"]) == 1
    response_marker = BOUNDARY["response_marker"]
    assert response_marker not in sent["system"] + sent["kwargs"]["input"]
    titles = [doc["title"] for doc in _published(workspace / "results")]
    assert titles.count(BOUNDARY["final_ac_title"]) == 1
    assert BOUNDARY["proposal_received_marker"] == response_marker
    record_property("test_evidence_ref", BOUNDARY["test_evidence_ref"])
    assert response_marker in BOUNDARY["test_evidence_ref"]


def test_one_adapter_call_one_publish_zero_external_calls(
    deployed, workspace, marked_prompt, transport, monkeypatch,
):
    # covers: DK-700d-3-ii
    # angle: criterion
    from kernel.standalone_agent import output, providers

    counts = {"adapter": 0, "publish": 0}
    real_author, real_write = providers.author, output.write_batch

    def counting_author(*args, **kwargs):
        counts["adapter"] += 1
        return real_author(*args, **kwargs)

    def counting_write(*args, **kwargs):
        counts["publish"] += 1
        return real_write(*args, **kwargs)

    read: list[str] = []

    class Watched(dict):
        def __getitem__(self, key):
            read.append(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            read.append(key)
            return super().get(key, default)

        def __contains__(self, key):
            read.append(key)
            return super().__contains__(key)

    graph = build_graph(deployed, {})
    monkeypatch.setattr(providers, "author", counting_author)
    monkeypatch.setattr(output, "write_batch", counting_write)
    monkeypatch.setattr(os, "environ", Watched(
        {k: v for k, v in os.environ.items() if k not in CREDENTIAL_VARS}))

    run = run_graph(graph, workspace, provider="claude")

    assert counts == {"adapter": BOUNDARY["adapter_call_count"], "publish": BOUNDARY["publish_count"]}
    assert len(transport["host"]) == 1
    assert len(transport["external"]) == BOUNDARY["external_call_count"] == 0
    assert not set(read) & set(CREDENTIAL_VARS)
    assert "env" not in transport["host"][0]["kwargs"]
    assert len(run.result.usage) == 1 and run.result.usage[0].calls == 1
    assert BOUNDARY["live_quality_claim"] is False
    assert not [key for key in run.result.diagnostics if "quality" in key.lower()]


def test_seam_uses_claude_provider_never_scripted(deployed, workspace, marked_prompt, transport):
    # covers: DK-700d-3-ii
    # angle: criterion
    assert (CASE["provider"], BOUNDARY["provider"], BOUNDARY["host_mode"]) == (
        "claude", "claude", "recorded")

    graph = build_graph(deployed, {})
    scripted = run_graph(graph, workspace, output="scripted", provider="scripted")

    # The control: the scripted provider cannot prove this seam.
    assert transport["host"] == []
    assert BOUNDARY["response_marker"] not in json.dumps(_published(workspace / "scripted"))
    assert scripted.result.diagnostics["provider"] == "scripted"

    recorded = run_graph(graph, workspace, output="recorded", provider=CASE["provider"])

    assert len(transport["host"]) == 1
    assert json.dumps(_published(workspace / "recorded")).count(BOUNDARY["final_ac_title"]) == 1
    assert recorded.result.diagnostics["provider"] == "claude"


def test_recorded_claude_seam_is_reachable_through_run_provider(
    deployed, workspace, marked_prompt, transport,
):
    # covers: DK-700d-3-ii
    # angle: reachability
    from kernel.standalone_agent.providers import run_provider
    from kernel.standalone_agent.runner import (
        admit_assignment, publish_candidate, validate_candidate, Candidate,
    )

    admitted = admit_assignment(
        json.loads((workspace / "assignment.json").read_text("utf-8")),
        workspace=workspace, install_root=deployed, output_dir=workspace / "results",
    )
    result, proposals = run_provider(
        "claude", admitted.invocation, list(admitted.ba_input["nodes"]), admitted.flow_ctx,
        admitted.parent_meta, admitted.ba_input["mock_data"], admitted.live_context,
    )

    assert len(transport["host"]) == 1
    assert BOUNDARY["prompt_marker"] in transport["host"][0]["system"]
    candidate = Candidate(result, proposals)
    files = validate_candidate(admitted, candidate, "claude")
    publish_candidate(admitted, candidate, files)
    docs = _published(workspace / "results")
    assert len(docs) == len(files)
    assert [doc["title"] for doc in docs].count(BOUNDARY["final_ac_title"]) == 1


def test_recorded_transport_run_is_labelled_recorded_boundary_never_live(
    deployed, workspace, marked_prompt, transport,
):
    # covers: DK-700d-3-ii
    # angle: criterion
    run = run_graph(build_graph(deployed, {}), workspace, provider="claude")

    assert run.disposition == "accepted"
    assert len(transport["host"]) == 1
    assert transport["external"] == []
    note = str(run.result.diagnostics.get("note", ""))
    assert "live claude code" not in json.dumps(run.result.diagnostics).lower(), (
        f"a recorded-transport run is reported as live: note={note!r}")
    assert "recorded-boundary" in note.lower(), (
        f"a recorded-transport run is not labelled recorded-boundary evidence: note={note!r}")


def test_undeclared_claude_run_is_labelled_live_claude_code(
    deployed, workspace, marked_prompt, undeclared_transport,
):
    # covers: DK-700d-3-ii
    # angle: criterion
    # The control for the label above: the boundary is still substituted (no network,
    # credentials or live process), but nothing declares it, so the default label applies.
    run = run_graph(build_graph(deployed, {}), workspace, provider="claude")

    assert run.disposition == "accepted"
    assert len(undeclared_transport["host"]) == 1
    assert undeclared_transport["external"] == []
    assert run.result.diagnostics["note"] == "live Claude Code"
