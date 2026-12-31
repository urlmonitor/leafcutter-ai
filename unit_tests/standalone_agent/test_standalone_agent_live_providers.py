"""Live Claude Code provider for the installed BA, kept separate from the offline suite.

DK-700a-2-ii: given the same versioned contract and a live Claude Code or Codex host,
the specialist completes under that one contract with the same input, tool-request and
artifact boundaries as the offline run; the live-provider run is recorded as a separate,
explicitly labelled case that is never substituted as proof for what the offline suite
asserts; and each provider is checked independently -- a missing or failing CLI names
that provider and the reason, while the other provider remains selectable.

No test in this file performs a real model call, sends any example externally, or
depends on whether a real "claude"/"codex" executable happens to be on PATH (this is
a Claude Code environment, so one often is). The native process boundary
(subprocess.run inside kernel.standalone_agent.ba.claude_host) is always a deterministic,
local fake. See eval/standalone-agent/consumer for the fixture flow/catalog/parent AC
this file reuses from the existing scripted-provider suite.
"""

import json
from pathlib import Path
import subprocess

import pytest
import yaml

pytestmark = pytest.mark.shared_layout_mutator


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _envelope():
    """One deterministic 'Claude finished successfully' response, two criteria."""
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "num_turns": 1,
        "usage": {"input_tokens": 23, "output_tokens": 58, "cache_read_input_tokens": 11},
        "modelUsage": {"claude-test": {}},
        "total_cost_usd": 0.19,
        "result": json.dumps({"criteria": [
            {"node": "detail", "title": "Choose a plant", "given": "an in-stock plant",
             "when": "the customer opens its detail page", "then": ["they can add it to the cart"]},
            {"node": "notify", "title": "Ask about restocking", "given": "an out-of-stock plant",
             "when": "the customer opens its detail page",
             "then": ["the add-to-cart button is replaced by a Notify me action"]},
        ]}),
    }


def _fake_host(monkeypatch, response, capture):
    """Stub the native process boundary deterministically; never contact a real model.

    Records one entry per attempted call: the argv, the subprocess kwargs, and (when
    present) the actual contents of the --system-prompt-file at call time -- read
    eagerly here because the production code runs the host inside a TemporaryDirectory
    that is gone by the time the call returns.
    """
    from kernel.standalone_agent.ba import claude_host

    monkeypatch.setattr(claude_host, "find_claude", lambda: "/fake/claude")

    def run(argv, **kwargs):
        system_text = None
        if "--system-prompt-file" in argv:
            system_path = Path(argv[argv.index("--system-prompt-file") + 1])
            if system_path.is_file():
                system_text = system_path.read_text("utf8")
        capture.append({"argv": argv, "kwargs": kwargs, "system": system_text})
        if isinstance(response, Exception):
            raise response
        return subprocess.CompletedProcess(argv, 0, json.dumps(response), "")

    monkeypatch.setattr(subprocess, "run", run)


def test_live_claude_run_completes_under_same_contract_as_offline(deployed, workspace, monkeypatch):
    # covers: DK-700a-2-ii
    # angle: criterion
    """Then: the specialist completes under the same contract, with the same input and
    artifact boundaries as the offline run, and is recorded as a separate, explicitly
    labelled case -- never substituted as proof for what the offline suite asserts.
    """
    from kernel.contracts.capability import CapabilityResult
    from kernel.standalone_agent.runner import run_assignment

    assignment = read(workspace / "assignment.json")
    offline_invocation, offline_result = run_assignment(
        assignment, workspace=workspace, install_root=deployed,
        output_dir=workspace / "results-offline", provider="scripted",
    )

    capture = []
    _fake_host(monkeypatch, _envelope(), capture)
    live_invocation, live_result = run_assignment(
        assignment, workspace=workspace, install_root=deployed,
        output_dir=workspace / "results-live", provider="claude",
    )

    assert isinstance(live_result, CapabilityResult)
    assert live_result.status.value == "completed"
    # Same contract: same input fingerprint, same output schema id, same shape of
    # published files as the offline run answering the identical assignment.
    assert live_invocation.input_fingerprint == offline_invocation.input_fingerprint
    assert live_result.output_schema_id == offline_result.output_schema_id
    assert sorted(live_result.output_payload["files"]) == sorted(offline_result.output_payload["files"])
    # Same tool-request boundary: no tool was offered or requested on the live call.
    assert len(capture) == 1
    argv = capture[0]["argv"]
    assert "--tools" in argv and argv[argv.index("--tools") + 1] == ""
    # Recorded as a separate, explicitly labelled case -- never the same label as
    # the offline run, and never substituted for it.
    assert live_result.diagnostics.get("provider") == "claude"
    assert offline_result.diagnostics.get("provider") == "scripted"
    assert live_result.usage[0].provider == "host"
    assert live_result.usage[0].calls == 1
    assert offline_result.usage[0].calls == 0


@pytest.mark.parametrize("layout", ["default", "gemini"])
def test_cli_live_provider_reaches_installed_prompt_and_writes_real_ac_file(
    deployed, workspace, monkeypatch, layout,
):
    # covers: DK-700a-2-ii
    # angle: reachability
    """Drive the real installed entry point (cli.main with real argv, the same surface
    the packaged `leafcutter agent run` launcher calls) end to end with --provider
    claude. The exact installed, catalog-selected role body -- not a hardcoded or
    source-checkout prompt, under either the default or a Gemini-only install layout
    -- must reach the live request, and Claude's returned behavior must drive a real
    AC YAML file that is actually written to disk and readable afterwards.
    """
    from kernel.standalone_agent import cli

    manifest_path = deployed / "role_catalog.json"
    manifest_original = manifest_path.read_bytes()
    for module in ("__init__", "scripted", "records", "claude", "claude_host"):
        assert (deployed / "kernel" / "standalone_agent" / "ba" / f"{module}.py").is_file()
    default_prompt = deployed / "agents" / "business-analyst.md"
    gemini_prompt = deployed / "gemini" / "agents" / "business-analyst.md"
    default_original = default_prompt.read_bytes()
    gemini_original = gemini_prompt.read_bytes()
    marker = f"LEAFCUTTER-TEST-MARKER-{layout}-only-this-installed-role-body"
    try:
        if layout == "gemini":
            manifest = json.loads(manifest_original)
            manifest["roles"]["business-analyst"]["compiled_prompt"] = "gemini/agents/business-analyst.md"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            gemini_prompt.write_text(gemini_original.decode("utf-8") + f"\n{marker}\n", encoding="utf-8")
        else:
            default_prompt.write_text(default_original.decode("utf-8") + f"\n{marker}\n", encoding="utf-8")

        capture = []
        response = _envelope()
        behavior = json.loads(response["result"])
        response_title = f"Select the {layout} host response"
        behavior["criteria"][0]["title"] = response_title
        response["result"] = json.dumps(behavior)
        _fake_host(monkeypatch, response, capture)
        monkeypatch.chdir(workspace)
        exit_code = cli.main(
            ["agent", "run", "business-analyst", "--provider", "claude",
             "--input", "assignment.json", "--output", "./results"],
            install_root=deployed,
        )

        assert exit_code == 0
        assert len(capture) == 1
        sent = capture[0]["system"] or ""
        assert marker in sent, "the catalog-selected installed role body did not reach the live request"

        results = sorted((workspace / "results").glob("*.yaml"))
        assert results, "expected the live run to write at least one real AC file to disk"
        parent = yaml.safe_load((workspace / "results" / "UXP-920a-1.yaml").read_text("utf8"))
        assert parent["title"] == response_title
        assert response_title not in sent and response_title not in capture[0]["kwargs"]["input"]
        doc = yaml.safe_load(results[0].read_text("utf8"))
        assert doc["id"].startswith("UXP-920a-")
        assert "cart" in doc["criteria"].lower() or "notify" in doc["criteria"].lower()
    finally:
        manifest_path.write_bytes(manifest_original)
        default_prompt.write_bytes(default_original)
        gemini_prompt.write_bytes(gemini_original)


def test_each_provider_checked_independently_names_the_unavailable_one(
    deployed, workspace, monkeypatch,
):
    # covers: DK-700a-2-ii
    # angle: boundary
    """Each provider is checked on its own: selecting --provider claude must actually
    probe the Claude Code CLI (not short-circuit on a hardcoded rejection), a missing
    executable must name 'claude' and the real reason, Codex must never reach that
    same probe and is a separately, explicitly named unavailable outcome, and neither
    failure blocks the scripted provider from remaining selectable in the very same
    workspace right afterwards.
    """
    from kernel.standalone_agent.ba import claude_host
    from kernel.standalone_agent.errors import ProviderUnavailableError
    from kernel.standalone_agent.runner import run_assignment

    calls = []

    missing_claude_message = "Claude Code executable is unavailable on PATH"

    def _missing_claude():
        calls.append("claude")
        raise ProviderUnavailableError(missing_claude_message)

    monkeypatch.setattr(claude_host, "find_claude", _missing_claude)
    assignment = read(workspace / "assignment.json")

    with pytest.raises(ProviderUnavailableError, match="unavailable on PATH"):
        run_assignment(assignment, workspace=workspace, install_root=deployed,
                       output_dir=workspace / "results", provider="claude")
    assert calls == ["claude"], "selecting --provider claude must actually probe the Claude CLI"
    assert not (workspace / "results").exists()

    with pytest.raises(ProviderUnavailableError, match="(?i)codex"):
        run_assignment(assignment, workspace=workspace, install_root=deployed,
                       output_dir=workspace / "results", provider="codex")
    assert calls == ["claude"], "selecting --provider codex must never probe the Claude CLI"
    assert not (workspace / "results").exists()

    _, result = run_assignment(assignment, workspace=workspace, install_root=deployed,
                               output_dir=workspace / "results", provider="scripted")
    assert result.status.value == "completed"
    assert calls == ["claude"], "the scripted provider must never probe the Claude CLI either"


@pytest.mark.parametrize("defect", [
    "missing_criterion", "duplicate_node", "blank_clause", "requested_tool",
    "missing_turns", "extra_turn", "invalid_turns",
    "over_budget", "host_error", "missing_usage", "missing_catalog",
])
def test_failed_or_blocked_live_call_never_publishes_or_falls_back_to_scripted(
    deployed, workspace, monkeypatch, defect,
):
    # covers: DK-700a-2-ii
    # angle: failure
    """A failed or blocked live attempt must never publish a proposal and must never
    silently retry through the scripted provider: the two providers' evidence stays
    separate, and a bad response, an exceeded budget, a requested tool, or a corrupt
    linked catalog is reported, never papered over by falling back to scripted output.
    """
    from kernel.standalone_agent.errors import AdmissionError, OutputRejectedError, ProviderUnavailableError
    from kernel.standalone_agent.runner import run_assignment

    response = _envelope()
    drafts = json.loads(response["result"])["criteria"]
    expect_zero_calls = False
    if defect == "missing_criterion":
        drafts.pop()
    elif defect == "duplicate_node":
        drafts[1]["node"] = "detail"
    elif defect == "blank_clause":
        drafts[1]["then"] = ["  "]
    elif defect == "requested_tool":
        response["permission_denials"] = [{"tool_name": "Bash"}]
    elif defect == "missing_turns":
        del response["num_turns"]
    elif defect == "extra_turn":
        response["num_turns"] = 5  # one over the limit of an answer by tool
    elif defect == "invalid_turns":
        response["num_turns"] = True
    elif defect == "over_budget":
        response["usage"]["output_tokens"] = 100000
    elif defect == "host_error":
        response["is_error"] = True
    elif defect == "missing_usage":
        del response["usage"]
    elif defect == "missing_catalog":
        catalog = next(workspace.rglob("*.mock.json"))
        catalog.write_text('{"id":"fern-and-fig/catalog","entities":{}}', encoding="utf-8")
        expect_zero_calls = True
    response["result"] = json.dumps({"criteria": drafts})

    capture = []
    _fake_host(monkeypatch, response, capture)
    assignment = read(workspace / "assignment.json")
    with pytest.raises((AdmissionError, OutputRejectedError, ProviderUnavailableError)):
        run_assignment(assignment, workspace=workspace, install_root=deployed,
                       output_dir=workspace / "results", provider="claude")

    assert len(capture) == (0 if expect_zero_calls else 1)
    assert not (workspace / "results").exists()
    assert "scripted" not in json.dumps([entry["argv"] for entry in capture])


@pytest.mark.parametrize("defect", [
    "bad_catalog", "unknown", "wrong_path", "absent", "wrong_name", "empty_body",
    "name_in_example", "unclosed", "malformed_yaml",
])
def test_invalid_installed_ba_never_starts_host(deployed, workspace, monkeypatch, defect):
    # covers: DK-700a-2-ii
    # angle: failure
    from kernel.standalone_agent.errors import AdmissionError
    from kernel.standalone_agent.runner import run_assignment

    manifest = deployed / "role_catalog.json"
    original = manifest.read_bytes()
    data = json.loads(original)
    entry = data["roles"]["business-analyst"]
    prompt = deployed / entry["compiled_prompt"]
    original_prompt = prompt.read_bytes()
    capture = []
    _fake_host(monkeypatch, _envelope(), capture)
    try:
        if defect == "bad_catalog":
            manifest.write_bytes(b"{")
        elif defect in ("unknown", "wrong_path"):
            if defect == "unknown":
                del data["roles"]["business-analyst"]
            else:
                entry["compiled_prompt"] = "agents/python-coder.md"
            manifest.write_text(json.dumps(data), encoding="utf8")
        elif defect == "absent":
            prompt.unlink()
        else:
            body = {
                "empty_body": "---\nname: business-analyst\n---\n",
                "wrong_name": "---\nname: wrong-role\n---\nInstructions",
                "name_in_example": "---\nname: python-coder\n---\nExample:\nname: business-analyst\n",
                "unclosed": "---\nname: business-analyst\nnever closed",
                "malformed_yaml": "---\nname: business-analyst\ntools: [\n---\nInstructions",
            }[defect]
            prompt.write_text(body, encoding="utf8")
        with pytest.raises(AdmissionError):
            run_assignment(read(workspace / "assignment.json"), workspace=workspace, install_root=deployed,
                           output_dir=workspace / "results", provider="claude")
        assert capture == []
        assert not (workspace / "results").exists()
    finally:
        manifest.write_bytes(original)
        prompt.write_bytes(original_prompt)
