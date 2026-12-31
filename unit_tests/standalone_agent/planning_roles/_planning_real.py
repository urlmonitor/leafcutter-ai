"""A small copy of this repository's own stores, and one run of a planning role over it.

Nothing here is hand-authored store content: the files are copied from the checkout, so a rule
that no real document satisfies cannot pass.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil

import yaml

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

AC = "docs/acceptance-criteria"
TRUTH = "docs/product-truth"
DK = f"{AC}/decision-kernel/DK-700-standalone-agent-execution"
#: A stored draft leaf with doc_links and a null contract, as the business analyst left it.
BA_RECORD = f"{AC}/ac-driven-dev/ACD-1600-single-source-buildable/ACD-1600g-5.yaml"
BA_ID = "ACD-1600g-5"
TRACK = "fern-and-fig/track-an-order"
BUILD_PAIR = "leafcutter/standalone-build-pair"
CATALOG = "fern-and-fig/catalog"
UX = "ux-prototyping"
SHOP_REQUEST = "Let a shopper see when their plants left the nursery."
KERNEL_REQUEST = "Show which role ran in the receipt of a standalone build."
_COPIED = (
    f"{AC}/index.yaml", f"{DK}/DK-700.yaml", f"{DK}/DK-700a.yaml", BA_RECORD,
    f"{TRUTH}/index.json", f"{TRUTH}/flows/{TRACK}.flow.json",
    f"{TRUTH}/flows/{BUILD_PAIR}.flow.json", "docs/ui-context.md", "docs/vision.md",
    "docs/roadmap.json", "config/ac_store_schema.json",
    "leafcutter-web/app/globals.css", "leafcutter-web/components/ui/kit.tsx",
)
_FOLDERS = (f"{TRUTH}/mock-data/fern-and-fig", f"{TRUTH}/mockups/fern-and-fig", f"{TRUTH}/schemas")


def workspace(base: Path) -> Path:
    """A consumer holding copies of real documents of this repository."""
    target = base / "real consumer"
    for relative in _COPIED:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(st.ROOT / relative, destination)
    for folder in _FOLDERS:
        shutil.copytree(st.ROOT / folder, target / folder, dirs_exist_ok=True)
    return target


def load_json(ws: Path, relative: str) -> dict:
    return json.loads((ws / relative).read_text(encoding="utf-8"))


def load_yaml(ws: Path, relative: str) -> dict:
    return yaml.safe_load((ws / relative).read_text(encoding="utf-8"))


def flow(ws: Path, name: str) -> dict:
    return load_json(ws, f"{TRUTH}/flows/{name}.flow.json")


def mockup(ws: Path, name: str) -> dict:
    return load_json(ws, f"{TRUTH}/mockups/{name}.mockup.json")


def catalog(ws: Path) -> dict:
    return load_json(ws, f"{TRUTH}/mock-data/{CATALOG}.mock.json")


def dumped(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def classification(ws: Path, *, request: str = SHOP_REQUEST, component: str = UX,
                   flow_: bool = True, data: bool = True, screen: bool = True,
                   decision: str = "extend", extends: str | None = TRACK,
                   entities: tuple[str, ...] = ("Order",), anomalies: tuple[str, ...] = ()) -> str:
    """Write one consistent classification and return its path."""
    needs = {"needs_flow": flow_, "needs_mock_data": data, "needs_mockup": screen}
    outcomes = {(True, True, True): "full-set", (True, False, False): "full-set",
                (False, True, True): "mockup+data", (False, False, True): "mockup-only",
                (False, True, False): "mock-data-only", (False, False, False): "none"}
    roles = (("needs_flow", st.FLOW), ("needs_mock_data", st.MOCK_DATA),
             ("needs_mockup", st.MOCKUP))
    st.put(ws / st.CLASSIFICATION, json.dumps({
        "request": request, "expected": needs, "outcome": outcomes[(flow_, data, screen)],
        "reason": "Test classification.", "builds_with": [], "component": component,
        "entities": list(entities), "decision": decision,
        "extends": extends if decision == "extend" else None,
        "dispatch": [role for need, role in roles if needs[need]],
        "anomalies": list(anomalies),
    }))
    return st.CLASSIFICATION


def upstream(ws: Path, request: str = SHOP_REQUEST, **kwargs) -> dict:
    return {"request": request, "classification": classification(ws, request=request, **kwargs)}


def handoff(ws: Path, from_role: str, paths: list[str]) -> dict:
    return {"from_role": from_role, "records": [{
        "id": Path(p).stem,
        "sha256": "sha256:" + hashlib.sha256((ws / p).read_bytes()).hexdigest()} for p in paths]}


def files_reply(contents: dict[str, str], **extra) -> str:
    return run.reply({"files": list(contents), **extra}, contents)


def call(deployed: Path, ws: Path, role: str, inputs: dict, reply_text: str, monkeypatch, capsys,
         *, roots: tuple[str, ...] = (".",), during=None, out: str = "results", seconds: int = 600):
    """One cli run with a fake Claude host; returns (code, receipt, host calls, stderr)."""
    from kernel.standalone_agent import cli

    st.put(ws / "assignment.json", json.dumps({
        "role": role, "goal": "Propose this planning stage's result.", **inputs,
        "role_policy": {"read_roots": list(roots), "write_mode": "proposal-only"},
        "limits": {"reads": 2000, "tokens": 10_000_000, "seconds": seconds},
    }))
    with monkeypatch.context() as patch:
        calls = run.fake_claude(patch, reply_text, during=during)
        patch.chdir(ws)
        capsys.readouterr()
        code = cli.main(["agent", "run", role, "--provider", "claude", "--input",
                         "assignment.json", "--output", out], install_root=deployed)
    captured = capsys.readouterr()
    return code, json.loads(captured.out), calls, captured.err


def sent(calls: list[dict]) -> dict:
    """The evidence the provider was given."""
    return json.loads(calls[0]["input"])


def extended_track(ws: Path) -> dict:
    """The stored track-an-order flow with one new step and its scenario."""
    data = copy.deepcopy(flow(ws, TRACK))
    step = {"id": "see-nursery-departure", "label": "See the departure", "order": 99,
            "description": "The customer sees when the plants left the nursery.",
            "actor_kind": "human", "screen": data["steps"][-1]["screen"],
            "io_contracts": {"not_applicable": "A person reads a screen; no JSON is handed on."}}
    data["steps"].append(step)
    data["acceptance_scenarios"].append({
        "for": step["id"], "given": "a shipped order", "when": "the customer opens it",
        "then": "the departure date is shown"})
    if "impl_summary" in data:
        data["impl_summary"]["not_started"] += 1
        data["impl_summary"]["total"] += 1
    data.update(readiness="draft", version=data["version"] + 1)
    return data


def flow_file(data: dict) -> dict[str, str]:
    return {f"flows/{data['id']}.flow.json": json.dumps(data, indent=2)}


def enriched(ws: Path) -> dict:
    """The stored business-analyst record with the technical planner's additions."""
    record = load_yaml(ws, BA_RECORD)
    record.update(
        readiness="reviewed", assigned_agent="python-coder", estimated_complexity="M",
        test_required=True, change_target=["code"],
        test_intent=[{"clause": "the outcome holds", "needs_test": True, "reason": "Behaviour."}],
        delivers_to={"agent": "test-writer", "contract": "A report naming each source."},
    )
    record["doc_links"] = [
        *record["doc_links"], {"path": "docs/vision.md", "relationship": "describes"}]
    return record


def wire(contract: str) -> dict:
    """A JSON handoff that consumes one contract as a whole object."""
    return {"consumes": [{"contract": contract, "fields": [
        {"path": "", "types": ["object"], "required": True}]}], "produces": [],
        "examples": [{"contract": contract, "mode": "projection", "origin": "illustrative",
                      "label": "Illustrative input", "value": {}}]}


def shop(base: Path, role: str) -> Path:
    """The pinned plant-shop consumer of one role."""
    return st.build_workspace(base, role)


def shop_inputs(ws: Path, role: str) -> dict:
    """The role's inputs over the plant-shop consumer."""
    data = st.assignment(ws, role)
    return {key: value for key, value in data.items()
            if key not in ("role", "goal", "role_policy", "limits")}


def shop_call(deployed: Path, ws: Path, role: str, files: dict[str, str], monkeypatch, capsys,
              **kwargs):
    """One run over the plant-shop consumer with ``files`` as the answer."""
    inputs = kwargs.pop("inputs", None) or shop_inputs(ws, role)
    answer = checks.reply_text(ws, role, ({"files": list(files)}, files))
    return call(deployed, ws, role, inputs, answer, monkeypatch, capsys, **kwargs)
