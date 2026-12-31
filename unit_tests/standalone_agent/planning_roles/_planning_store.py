"""The pinned consumer store of the planning-role tests (DK-700a-5-x).

Every upstream result a role needs is a fixture here, written by the real serializer
(yaml.safe_dump / json.dumps) or by the real pre-pass script. No role's fixture is produced by
running another role, and nothing here comes from the build-pair group.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "docs" / "product-truth" / "schemas"
BA_FIXTURE = ROOT / "eval" / "standalone-agent" / "consumer"

TRIAGE = "ac-triage"
CLASSIFIER = "pt-classifier"
MOCK_DATA = "mock-data-author"
MOCKUP = "mockup-author"
FLOW = "flow-author"
OWNER = "product-owner"
BA = "business-analyst"
ITPO = "it-po"
DESIGNER = "test-designer"

DECISION_ROLES = (TRIAGE, CLASSIFIER)
TRUTH_ROLES = (MOCK_DATA, MOCKUP, FLOW)
RECORD_ROLES = (OWNER, ITPO, DESIGNER)
NEW_ROLES = DECISION_ROLES + TRUTH_ROLES + RECORD_ROLES
ALL_ROLES = NEW_ROLES + (BA,)
HANDOFF_FROM = {ITPO: BA, DESIGNER: ITPO}

COMPONENT = "ux-prototyping"
REQUEST = "Let a shopper ask to be told when a sold out plant is back."
CLASSIFICATION = "upstream/classification.json"
PRE_PASS = "upstream/pre-pass.json"
DATASET = "plant-shop/catalog"
SCREEN = "plant-detail"
STORE = "docs/acceptance-criteria/plant-shop"
CLAUSE = "the answer is 'notify-me'."
CRITERIA = (
    "Given a plant with no stock,\nWhen availability is read,\n"
    "Then the answer is 'notify-me'."
)
L2_IDS = ("PLT-100a-1", "PLT-100a-2")
PROTOTYPE_RECORDS = [
    {"id": "snake-plant", "name": "Snake Plant", "stock": 0, "status": "out-of-stock"},
    {"id": "golden-pothos", "name": "Golden Pothos", "stock": 8, "status": "in-stock"},
]


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def record(ac_id: str, level: str, parent: str | None, origin: str, **extra) -> dict:
    data = {
        "id": ac_id, "title": f"Sold out plants offer a notification ({ac_id})",
        "component": COMPONENT, "components": ["ux_prototyping"], "level": level,
        "status": "active", "readiness": "draft", "work_status": "todo",
        "criteria": CRITERIA, "depends_on": [parent] if parent else [],
        "origin_agent": origin, "created": "2026-12-24",
    }
    data.update(extra)
    return data


def intent() -> list[dict]:
    return [{"clause": CLAUSE, "needs_test": True, "reason": "Computed behaviour."}]


def planned_fields() -> dict:
    """The fields the technical planner adds; also what an it-po proposal must carry."""
    return {
        "assigned_agent": "python-coder", "change_target": ["code"], "test_required": True,
        "test_intent": intent(), "estimated_complexity": "S",
        "declared_files": [{"path": "src/shop/availability.py", "state": "existing"}],
    }


def write_record(workspace: Path, data: dict) -> Path:
    path = workspace / STORE / f"{data['id']}.yaml"
    put(path, yaml.safe_dump(data, sort_keys=False))
    return path


def stored(workspace: Path, ac_id: str) -> dict:
    return yaml.safe_load((workspace / STORE / f"{ac_id}.yaml").read_text(encoding="utf-8"))


def digest(workspace: Path, ac_id: str) -> str:
    return "sha256:" + hashlib.sha256((workspace / STORE / f"{ac_id}.yaml").read_bytes()).hexdigest()


def handoff(workspace: Path, role: str, ids: tuple[str, ...] = L2_IDS) -> dict:
    """The upstream result handed over: which stage, which records, at which content."""
    return {"from_role": HANDOFF_FROM[role],
            "records": [{"id": i, "sha256": digest(workspace, i)} for i in ids]}


def classification() -> dict:
    return {
        "request": REQUEST,
        "expected": {"needs_flow": True, "needs_mock_data": True, "needs_mockup": True},
        "outcome": "full-set", "reason": "A journey over records with a screen.",
        "builds_with": ["frontend-coder"], "component": COMPONENT, "entities": ["Plant"],
        "decision": "extend", "extends": DATASET,
        "dispatch": ["mock-data-author", "mockup-author", "flow-author"], "anomalies": [],
    }


def dataset() -> dict:
    return {
        "id": DATASET, "component": COMPONENT, "status": "active", "readiness": "approved",
        "version": 1,
        "invariants": ["Plant.status == 'out-of-stock' iff Plant.stock == 0"],
        "entities": {"Plant": {
            "fields": {"id": "string", "name": "string", "stock": "integer", "status": "enum"},
            "records": [dict(item) for item in PROTOTYPE_RECORDS],
        }},
    }


def mockup(screen: str) -> dict:
    return {
        "id": f"plant-shop/{screen}", "component": COMPONENT, "screen": screen,
        "title": "Plant detail", "summary": "One plant with its stock state.",
        "entities": ["Plant"], "source": "mock", "renders": f"{screen}.html",
        "status": "active", "readiness": "draft", "version": 1, "mock_data_ref": DATASET,
        "provenance": [{"action": "authored", "by": "mockup-author", "date": "2026-12-24"}],
    }


def screen_html() -> str:
    return "<!doctype html>\n<title>Plant</title>\n<h1>Snake Plant</h1>\n<button>Notify me</button>\n"


def _put_product_truth(workspace: Path) -> None:
    store = workspace / "docs/product-truth"
    put(store / "index.json", json.dumps({
        "version": 1, "description": "Plant shop", "search_dimensions": [],
        "entity_registry": ["Plant"],
        "artifacts": [
            {"id": DATASET, "type": "mock-data", "component": COMPONENT,
             "path": "mock-data/plant-shop/catalog.mock.json"},
            {"id": f"plant-shop/{SCREEN}", "type": "mockup", "component": COMPONENT,
             "screen": SCREEN, "path": f"mockups/plant-shop/{SCREEN}.mockup.json"},
        ],
    }))
    put(store / "mock-data/plant-shop/catalog.mock.json", json.dumps(dataset(), indent=2))
    put(store / f"mockups/plant-shop/{SCREEN}.mockup.json", json.dumps(mockup(SCREEN), indent=2))
    put(store / f"mockups/plant-shop/{SCREEN}.html", screen_html())


def _put_pre_pass(workspace: Path) -> None:
    """The real pre-pass script's report over the stored records."""
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts/ac_store/design_prepass.py"),
         "--ids", ",".join(L2_IDS), "--store-root", str(workspace / "docs/acceptance-criteria"),
         "--repo-root", str(workspace)],
        capture_output=True, timeout=600,
    )
    assert run.returncode == 0, run.stderr
    path = workspace / PRE_PASS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(run.stdout)


def _ba_workspace(workspace: Path) -> Path:
    shutil.copytree(BA_FIXTURE, workspace)
    shutil.copyfile(BA_FIXTURE / "assignment.json", workspace / "assignment.json")
    return workspace


def build_workspace(base: Path, role: str) -> Path:
    """A consumer holding the pinned store and the upstream result ``role`` is handed."""
    workspace = base / f"consumer for {role}"
    if role == BA:
        return _ba_workspace(workspace)
    put(workspace / "docs/acceptance-criteria/index.yaml", yaml.safe_dump({
        "components": [{"id": COMPONENT, "prefix": "PLT", "description": "Plant shop"}],
    }))
    write_record(workspace, record("PLT-100", "L0", None, OWNER, title="Never miss a restock"))
    write_record(workspace, record("PLT-100a", "L1", "PLT-100", OWNER))
    for ac_id in L2_IDS:
        extra = dict(planned_fields(), readiness="reviewed") if role == DESIGNER else {}
        write_record(workspace, record(ac_id, "L2", "PLT-100a", BA, **extra))
    put(workspace / "src/shop/availability.py", 'def availability(stock):\n    return "in-stock"\n')
    put(workspace / "unit_tests/shop/test_existing.py", "def test_existing():\n    assert True\n")
    _put_product_truth(workspace)
    put(workspace / CLASSIFICATION, json.dumps(classification()))
    if role == DESIGNER:
        _put_pre_pass(workspace)
    put(workspace / "assignment.json", json.dumps(assignment(workspace, role)))
    return workspace


def _inputs(workspace: Path, role: str) -> dict:
    upstream = {"classification": CLASSIFICATION, "request": REQUEST}
    if role in (TRIAGE, OWNER):
        return {"request": REQUEST, "component": COMPONENT}
    if role == CLASSIFIER:
        return {"request": REQUEST}
    if role == MOCK_DATA:
        return upstream
    if role == MOCKUP:
        return {**upstream, "mock_data": DATASET}
    if role == FLOW:
        return {**upstream, "mock_data": DATASET, "mockups": [f"plant-shop/{SCREEN}"]}
    inputs: dict = {"handoff": handoff(workspace, role)}
    if role == DESIGNER:
        inputs["pre_pass_report"] = PRE_PASS
    return inputs


def assignment(workspace: Path, role: str, **overrides) -> dict:
    """The one assignment contract of a planning role; an override of None drops the field."""
    if role == BA:
        data = read_json(workspace / "assignment.json")
    else:
        data = {
            "role": role, "goal": "Propose this planning stage's result.",
            **_inputs(workspace, role),
            "role_policy": {
                "read_roots": ["docs", "upstream", "src", "unit_tests"],
                "write_mode": "proposal-only",
            },
            "limits": {"reads": 60, "tokens": 200000, "seconds": 600},
        }
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}
