"""Exercise the installed, scripted agent command from an unrelated consumer.

The package and its inputs move together. Expected results remain outside the
consumer. No test patches the shipped code or puts the checkout on PYTHONPATH.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent"
FILES = ["UXP-920a-1.yaml", "UXP-920a-1-i.yaml"]
ASSETS = (
    "requirements-standalone-agent.txt",
    "kernel/__init__.py",
    "kernel/contracts/work.py",
    "kernel/contracts/capability.py",
    "kernel/standalone_agent/runner.py",
    "schemas/standalone-cli-assignment.schema.json",
    "schemas/standalone-cli-result.schema.json",
    "schemas/standalone-ba-input.schema.json",
    "schemas/standalone-ba-output.schema.json",
    "schemas/ac_store_schema.json",
    "agents/business-analyst.md",
    "bin/leafcutter",
    "bin/leafcutter.cmd",
)
pytestmark = pytest.mark.shared_layout_mutator


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_cli(deployed, workspace, *, provider="scripted", output="./results", code=0,
            role="business-analyst", source="assignment.json"):
    existing = {p.name: p.read_bytes() for p in (workspace / "results").glob("*") if p.is_file()}
    launcher = deployed / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    assert launcher.is_file(), f"Missing installed launcher {launcher.name}"
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT", "HOME", "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join([str(launcher.parent), str(Path(sys.executable).parent), env["PATH"]])
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [str(launcher), "agent", "run", role, "--provider", provider,
         "--input", source, "--output", output],
        cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=60,
    )
    assert result.returncode == code, (result.stdout, result.stderr)
    receipt = json.loads(result.stdout)
    jsonschema.validate(receipt, read(ROOT / "docs/product-truth/schemas/standalone-cli-result.schema.json"))
    assert receipt["provider"] == provider
    if code:
        assert receipt["files"] == [] and receipt["error"]
        assert receipt["status"] == ("blocked" if code == 2 else "failed")
        assert {p.name: p.read_bytes() for p in (workspace / "results").glob("*")} == existing
    else:
        assert receipt["status"] == "completed" and receipt["error"] is None
        assert sorted(receipt["files"]) == sorted(FILES)
    return receipt, result.stderr


def run_direct(deployed, workspace):
    assert (deployed / "kernel/standalone_agent/runner.py").is_file()
    from kernel.standalone_agent.runner import run_assignment

    return run_assignment(
        read(workspace / "assignment.json"), workspace=workspace, install_root=deployed,
        output_dir=workspace / "results", provider="scripted",
    )


def snapshot(workspace):
    return {p.relative_to(workspace): p.read_bytes() for p in (workspace / "docs").rglob("*") if p.is_file()}


def test_explicit_assignment_becomes_one_invocation(deployed, workspace):
    # covers: DK-700a-1
    from kernel.contracts.work import CapabilityInvocation

    invocation, _ = run_direct(deployed, workspace)
    assert isinstance(invocation, CapabilityInvocation)
    source = read(workspace / "assignment.json")
    assert invocation.input_payload == {k: source[k] for k in ("parent", "flow", "nodes", "mock_data")}
    assert invocation.input_fingerprint and invocation.versions and invocation.input_payload_schema
    assert invocation.attempt == 1 and invocation.continuation is None and not invocation.child_outcomes


@pytest.mark.parametrize("override", [
    {"nodes": ["detail", "unknown"]}, {"role": "unknown"},
    {"role_policy": {"read_roots": ["docs/product-truth"], "write_mode": "proposal-only"}},
])
def test_command_blocks_missing_or_unauthorized_context(deployed, workspace, override):
    # covers: DK-700a-1
    path = workspace / "assignment.json"
    path.write_text(json.dumps({**read(path), **override}), encoding="utf-8")
    run_cli(deployed, workspace, code=2)


def test_typed_result_is_linked_and_costed(deployed, workspace):
    # covers: DK-700a-2
    from kernel.contracts.capability import CapabilityResult

    invocation, result = run_direct(deployed, workspace)
    assert isinstance(result, CapabilityResult)
    assert result.invocation_id == invocation.id
    assert result.status.value == "completed"
    assert result.usage and result.usage[0].duration_ms is not None
    assert "detail" in result.model_dump_json() and "notify" in result.model_dump_json()
    assert result.usage[0].cost_usd == 0 and result.usage[0].cost_provenance != "unavailable"
    assert result.evidence or result.diagnostics


def test_unavailable_host_does_not_fall_back_to_scripted(deployed, workspace, monkeypatch):
    # covers: DK-700a-2
    # Drop every PATH entry that holds a "claude" executable so this assertion holds
    # even once DK-700a-2-ii implements a real Claude Code adapter -- it must never
    # depend on whether a live "claude" CLI happens to be installed on the machine
    # running the suite. PATH is filtered, not emptied: the POSIX launcher's
    # "#!/usr/bin/env sh" shebang still has to find sh. See DK-700a-2-ii.
    kept = [d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and shutil.which("claude", path=d) is None]
    monkeypatch.setenv("PATH", os.pathsep.join(kept))
    receipt, _ = run_cli(deployed, workspace, provider="claude", code=3)
    assert "claude" in receipt["error"].lower()


def test_no_live_network_or_provider_usage(deployed, workspace, monkeypatch):
    # covers: DK-700a-2-i
    def forbidden(*args, **kwargs):
        pytest.fail("The offline check attempted to contact a host")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    _, result = run_direct(deployed, workspace)
    assert all(u.calls == 0 and u.input_tokens == u.output_tokens == 0 for u in result.usage)
    assert "scripted" in result.model_dump_json()


def test_scripted_evidence_stays_separate(deployed, workspace):
    # covers: DK-700a-2-i
    receipt, _ = run_cli(deployed, workspace)
    assert receipt["provider"] == "scripted"


def test_each_proposal_is_a_separate_file(deployed, workspace):
    # covers: DK-700a-3
    _, result = run_direct(deployed, workspace)
    assert sorted(result.output_payload["files"]) == sorted(FILES)
    assert sorted(p.name for p in (workspace / "results").iterdir()) == sorted(FILES)


def test_no_canonical_changes(deployed, workspace):
    # covers: DK-700a-3
    before = snapshot(workspace)
    run_cli(deployed, workspace)
    assert snapshot(workspace) == before


def test_actual_files_have_valid_links_and_schema(deployed, workspace):
    # covers: DK-700a-4
    run_direct(deployed, workspace)
    schema = read(ROOT / "config/ac_store_schema.json")
    records = [yaml.safe_load((workspace / "results" / name).read_text("utf8")) for name in FILES]
    for data, node in zip(records, ("detail", "notify"), strict=True):
        jsonschema.validate(data, schema)
        assert data["product_truth"][0]["node"] == node
    parent, child = records
    assert parent["depends_on"] == ["UXP-920a"]
    assert child["depends_on"] == [parent["id"]] and child["id"] in parent["covered_by"]


def test_output_cannot_target_the_canonical_store(deployed, workspace):
    # covers: DK-700a-4
    before = snapshot(workspace)
    run_cli(deployed, workspace, output="docs/acceptance-criteria/unreviewed", code=4)
    assert snapshot(workspace) == before


def test_installed_dependencies(deployed):
    # covers: DK-700e-1
    assert not [path for path in ASSETS if not (deployed / path).is_file()]
    mappings = read(deployed.parent / ".build_manifest.json")["output_mappings"]
    for launcher in ("bin/leafcutter", "bin/leafcutter.cmd"):
        entry = mappings[f".leafcutter/{launcher}"]
        assert entry["template"].endswith(f"templates/{launcher}")
        assert entry["expected_output_hash"] == hashlib.sha256((deployed / launcher).read_bytes()).hexdigest()


def test_can_move_the_installation_and_run_without_checkout(deployed, workspace):
    # covers: DK-700e-1
    for path in ASSETS:
        asset = deployed / path
        assert asset.is_file(), path
        assert str(ROOT) not in asset.read_text("utf8") and ROOT.as_posix() not in asset.read_text("utf8")
    run_cli(deployed, workspace)


def test_moved_install_runs_optional_graph_without_checkout(deployed, workspace):
    # covers: DK-700f-1
    # angle: real_artifact
    """Load the installed node with isolated Python and compare the CLI artifacts."""
    direct = run_cli(deployed, workspace)
    extra = (deployed / "requirements-standalone-graph.txt").read_text("utf8")
    assert "-r requirements-standalone-agent.txt" in extra
    assert "langgraph==" in extra
    assert "langgraph" not in (deployed / "requirements-standalone-agent.txt").read_text("utf8")
    script = """
import json
from pathlib import Path
import sys
install = Path(sys.argv[1])
sys.path.insert(0, str(install))
from kernel.standalone_agent import graph_node
assert Path(graph_node.__file__).resolve().is_relative_to(install.resolve())
assignment = json.loads(Path("assignment.json").read_text("utf8"))
invocation, result = graph_node.run_via_graph_node(
    assignment, workspace=Path.cwd(), install_root=install,
    output_dir=Path.cwd() / "via_graph", provider="scripted",
)
assert result.invocation_id == invocation.id
print(json.dumps(result.output_payload["files"]))
"""
    run = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script, str(deployed)],
        cwd=workspace, capture_output=True, encoding="utf-8", timeout=60,
    )
    assert run.returncode == 0, (run.stdout, run.stderr)
    names = json.loads(run.stdout)
    assert sorted(names) == sorted(direct[0]["files"]) == sorted(FILES)
    for name in names:
        assert (workspace / "via_graph" / name).read_bytes() == (workspace / "results" / name).read_bytes()


def test_one_stdout_receipt_matches_published_files(deployed, workspace):
    # covers: DK-700f-2
    receipt, _ = run_cli(deployed, workspace)
    assert set(receipt) == {"status", "files", "provider", "error"}
    assert sorted(receipt["files"]) == sorted(p.name for p in (workspace / "results").iterdir())


def test_unsafe_destination_creates_no_files(deployed, workspace):
    # covers: DK-700f-2
    run_cli(deployed, workspace, output="../outside", code=4)
    assert not (workspace.parent / "outside").exists()


def test_input_sensitive_offline_proposals(deployed, workspace):
    # covers: DK-700e-2
    flow = next((workspace / "docs/product-truth/flows").rglob("*.flow.json"))
    data = read(flow)
    data["acceptance_scenarios"][0]["then"] = "the customer can reserve this item for pickup"
    flow.write_text(json.dumps(data), encoding="utf-8")
    run_cli(deployed, workspace)
    assert "reserve" in (workspace / "results" / FILES[0]).read_text("utf8").lower()


def test_clean_consumer_matches_separate_expected_records(deployed, workspace):
    # covers: DK-700e-2
    assert not (workspace / "expected").exists()
    run_cli(deployed, workspace)
    for name in FILES:
        expected = yaml.safe_load((FIXTURE / "expected/ac" / name).read_text("utf8"))
        actual = yaml.safe_load((workspace / "results" / name).read_text("utf8"))
        for key in ("id", "level", "depends_on", "covered_by"):
            assert actual[key] == expected[key]
        text = actual["criteria"].lower()
        assert ("notify me" if actual["level"] == "L3" else "cart") in text


@pytest.mark.parametrize("asset", [
    "schemas/standalone-ba-input.schema.json", "agents/business-analyst.md",
    "schemas/standalone-cli-result.schema.json", "schemas/standalone-ba-output.schema.json",
    "schemas/ac_store_schema.json",
])
def test_missing_asset_is_named_and_blocks_before_work(deployed, workspace, asset):
    # covers: DK-700e-2-i
    required = deployed / asset
    assert required.is_file()
    backup = required.with_suffix(".held")
    required.rename(backup)
    try:
        receipt, stderr = run_cli(deployed, workspace, code=2)
        assert required.name in (stderr + receipt["error"])
    finally:
        backup.rename(required)


def test_corrupt_schema_cannot_fall_back_to_the_checkout(deployed, workspace):
    # covers: DK-700e-2-i
    schema = deployed / "schemas/standalone-ba-input.schema.json"
    assert schema.exists()
    original = schema.read_bytes()
    try:
        schema.write_text("{", encoding="utf-8")
        receipt, stderr = run_cli(deployed, workspace, code=2)
        assert schema.name in (stderr + receipt["error"])
    finally:
        schema.write_bytes(original)


@pytest.mark.parametrize("kind", ["parent", "flow", "catalog", "ancestor"])
def test_rejects_mismatched_or_missing_references(deployed, workspace, kind):
    # covers: DK-700a-1
    docs = workspace / "docs"
    if kind == "ancestor":
        next(docs.rglob("UXP-920.yaml")).rename(workspace / "withheld.yaml")
    elif kind == "parent":
        path = next(docs.rglob("UXP-920a.yaml"))
        parent = yaml.safe_load(path.read_text("utf8"))
        path.write_text(yaml.safe_dump({**parent, "id": "UXP-920b"}), encoding="utf-8")
    else:
        path = next(docs.rglob("*.flow.json" if kind == "flow" else "*.mock.json"))
        path.write_text(json.dumps({**read(path), "id": "different/project"}), encoding="utf-8")
    run_cli(deployed, workspace, code=2)


def test_too_small_read_budget_blocks_before_publication(deployed, workspace):
    # covers: DK-700f-2
    path = workspace / "assignment.json"
    data = read(path)
    data["limits"]["reads"] = 0
    path.write_text(json.dumps(data), encoding="utf-8")
    run_cli(deployed, workspace, code=2)


def test_refusal_preserves_existing_files(deployed, workspace):
    # covers: DK-700a-4
    (workspace / "results").mkdir()
    previous = workspace / "results" / FILES[1]
    previous.write_text("Existing user work", encoding="utf-8")
    run_cli(deployed, workspace, code=4)
    assert previous.read_text("utf8") == "Existing user work"
    assert not (workspace / "results" / FILES[0]).exists()


def test_cli_role_must_agree_with_assignment(deployed, workspace):
    # covers: DK-700f-2
    run_cli(deployed, workspace, role="coder", code=2)


def test_input_must_be_in_consumer(deployed, workspace):
    # covers: DK-700f-2
    shutil.copyfile(workspace / "assignment.json", workspace.parent / "elsewhere.json")
    run_cli(deployed, workspace, source="../elsewhere.json", code=2)


@pytest.mark.parametrize("kind", ["catalog_reference", "malformed_node", "index", "goal"])
def test_invalid_context_blocks_cli(deployed, workspace, kind):
    # covers: DK-700a-1
    if kind == "index":
        (workspace / "docs/acceptance-criteria/index.yaml").rename(workspace / "held.yaml")
    elif kind == "goal":
        path = workspace / "assignment.json"
        path.write_text(json.dumps({**read(path), "goal": "  "}), encoding="utf-8")
    else:
        path = next((workspace / "docs").rglob("*.flow.json"))
        data = read(path)
        if kind == "malformed_node":
            data["steps"] = [None]
        else:
            data["mock_data_ref"] = "elsewhere/catalog"
        path.write_text(json.dumps(data), encoding="utf-8")
    run_cli(deployed, workspace, code=2)


def test_declared_runtime_dependencies(deployed):
    # covers: DK-700e-1
    requirements = (deployed / "requirements-standalone-agent.txt").read_text("utf8").lower()
    for package in ("jsonschema", "pyyaml", "pydantic", "typing-extensions"):
        assert any(line.startswith(package) for line in requirements.splitlines())


def test_launcher_discovers_catalog_entries_generically(deployed, workspace):
    # covers: DK-700a-5-i
    # angle: reachability
    """Exercise all three outcomes through the same installed command."""
    run_cli(deployed, workspace, role="business-analyst")
    assignment = read(workspace / "assignment.json")
    probe = workspace / "role-probe.json"
    messages = {}
    unknown = "definitely-not-a-real-role-xyz"
    for role in ("python-coder", "pr-reviewer", unknown):
        # Match the role in the command and input. Otherwise the mismatch
        # would block admission before the installed catalog was consulted.
        probe.write_text(json.dumps({**assignment, "role": role}), encoding="utf-8")
        receipt, _ = run_cli(deployed, workspace, role=role, source=probe.name, code=2)
        assert role in receipt["error"]
        messages[role] = receipt["error"].replace(role, "<ROLE>")

    assert messages["python-coder"] == messages["pr-reviewer"]
    assert "recognized" in messages["python-coder"].lower()
    assert "unknown" in messages[unknown].lower()
    assert messages[unknown] != messages["python-coder"]


@pytest.mark.parametrize("defect", ["orphan", "wrong_source", "missing_branch", "wrong_manifest", "schema"])
def test_corrupt_provider_output_is_never_published(deployed, workspace, monkeypatch, defect):
    # covers: DK-700a-4
    from kernel.standalone_agent import runner
    from kernel.standalone_agent.errors import OutputRejectedError

    original = runner.run_provider

    def corrupt(*args, **kwargs):
        result, batch = original(*args, **kwargs)
        if defect == "orphan":
            batch[1].data["depends_on"] = ["UXP-920a-2"]
        elif defect == "wrong_source":
            batch[0].data["product_truth"][0]["flow"] = "elsewhere/another"
        elif defect == "missing_branch":
            batch.pop()
            batch[0].data["covered_by"] = []
            result.output_payload["files"].pop()
        elif defect == "wrong_manifest":
            result.output_payload["files"].pop()
        else:
            del batch[0].data["title"]
        return result, batch

    monkeypatch.setattr(runner, "run_provider", corrupt)
    with pytest.raises(OutputRejectedError):
        run_direct(deployed, workspace)
    assert not list((workspace / "results").glob("*"))


@pytest.mark.parametrize("kind", ["version", "prompt", "contract", "missing"])
def test_invalid_role_catalog_blocks_before_execution(deployed, workspace, kind):
    # covers: DK-700a-5-i
    # angle: failure
    path = deployed / "role_catalog.json"
    original = path.read_bytes()
    manifest = json.loads(original)
    entry = manifest["roles"]["business-analyst"]
    if kind == "version":
        manifest["version"] = 999
    elif kind == "prompt":
        entry["compiled_prompt"] = "agents/python-coder.md"
    elif kind == "contract":
        entry["output_contract"] = "../outside.json"
    try:
        if kind == "missing":
            path.unlink()
        else:
            path.write_text(json.dumps(manifest), encoding="utf-8")
        receipt, _ = run_cli(deployed, workspace, code=2)
        assert "catalog" in receipt["error"]
    finally:
        path.write_bytes(original)


def test_catalog_selects_the_installed_platform_prompt(deployed, workspace):
    # covers: DK-700a-5-i
    # angle: deployed
    # A Gemini-only install has no Claude prompt to fall back to.
    manifest = deployed / "role_catalog.json"
    original = manifest.read_bytes()
    data = json.loads(original)
    role = "business-analyst"
    prompt = deployed / "agents" / f"{role}.md"
    gemini = deployed / "gemini" / "agents" / prompt.name
    assert gemini.read_bytes() == prompt.read_bytes()
    data["roles"][role]["compiled_prompt"] = gemini.relative_to(deployed).as_posix()
    saved = prompt.with_suffix(".held")
    prompt.rename(saved)
    try:
        manifest.write_text(json.dumps(data), encoding="utf-8")
        run_cli(deployed, workspace)
    finally:
        manifest.write_bytes(original)
        saved.rename(prompt)
