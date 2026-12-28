"""Shared helpers of the DK-900d-1-ii tests (not a test module)."""
import json
import types

import yaml

from kernel.contracts.capability import Usage
from kernel.standalone_agent import runner
from kernel.standalone_agent.ba import claude as ba_claude
from kernel.standalone_agent.errors import StandaloneAgentError

PARENT = "UXP-920a"
FLOW_KEYS = ("flow", "nodes", "mock_data")
SEVEN_KEYS = ("key", "under", "title", "given", "when", "then", "relates_to")


def assignment_of(workspace, flowless=True):
    data = json.loads((workspace / "assignment.json").read_text(encoding="utf-8"))
    if flowless:
        for key in FLOW_KEYS:
            data.pop(key, None)
    return data


def parent_dir(workspace):
    return next(workspace.rglob(f"{PARENT}.yaml")).parent


def put(workspace, rid, level, title, work="todo"):
    record = {"id": rid, "level": level, "title": title, "work_status": work,
              "criteria": f"Given {rid} is stored,\nWhen read,\nThen it is seen."}
    (parent_dir(workspace) / f"{rid}.yaml").write_text(
        yaml.safe_dump(record, sort_keys=False), encoding="utf-8")


def entry(key, under="", relates=None, **over):
    entry = {"key": key, "under": under, "title": f"Title {key}", "given": f"given {key}",
             "when": f"when {key}", "then": f"then {key}", "relates_to": relates or []}
    entry.update(over)
    return entry


def answer(entries):
    return json.dumps({"criteria": entries})


def usage():
    return Usage(provider="native", model_id="fake", input_tokens=0, output_tokens=0,
                 duration_ms=0, cost_usd=0.0, cost_provenance="reported", calls=1)


def run_once(deployed, workspace, tmp_path, monkeypatch, *, assignment=None, provider="scripted",
         response=None, **extra):
    """Run the public entry once; return the refusal, the result, the output folder and the calls."""
    calls = []

    def fake(frame, role, evidence, **kwargs):
        calls.append(types.SimpleNamespace(frame=frame, evidence=evidence, kwargs=kwargs))
        return response, usage()

    if provider == "claude":
        monkeypatch.setattr(ba_claude, "run_installed_role", fake)
    out = workspace / "results" / tmp_path.name
    exc = result = None
    try:
        _, result = runner.run_assignment(
            assignment if assignment is not None else assignment_of(workspace),
            workspace=workspace, install_root=deployed, output_dir=out, provider=provider, **extra)
    except StandaloneAgentError as err:
        exc = err
    return types.SimpleNamespace(exc=exc, result=result, out=out, calls=calls)


def yamls(out):
    return sorted(p.name for p in out.glob("*.yaml")) if out.exists() else []


def load(out, rid):
    return yaml.safe_load((out / f"{rid}.yaml").read_text(encoding="utf-8"))
