"""The valid reply of each planning role and the independent check of its published result.

The checks use the repository's own schemas and product-truth checkers; they invent no rule
beside them except what the role's template states.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import jsonschema
import yaml

from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import published, reply

_SCRIPTS = str(st.ROOT / "docs" / "product-truth" / "scripts")

FLOW_PATH = "flows/plant-shop/notify.flow.json"
NEW_SCREEN = "plant-notify"
DECISION_FILE = "decision.json"
#: Records of the business-analyst fixture as published before this change (every date set to one day).
BA_FILES = ["UXP-920a-1-i.yaml", "UXP-920a-1.yaml"]
BA_DIGEST_DAY = "2026-12-24"
BA_DIGEST = "4488c160ea599991f7eef542b03aa3754cfc21a4bd0bb0d13d6160cfb7bcc731"


def flow(screen: str = st.SCREEN) -> dict:
    return {
        "id": "plant-shop/notify", "component": st.COMPONENT, "name": "Ask about a restock",
        "summary": "A shopper asks to be told when a sold out plant returns.", "kind": "user",
        "source": "mock", "realization": "spec", "status": "active", "readiness": "draft",
        "version": 1, "entities": ["Plant"], "mock_data_ref": st.DATASET,
        "steps": [{
            "id": "open-plant", "label": "Open the plant", "order": 1, "screen": screen,
            "description": "The shopper opens a sold out plant and sees that it can notify them.",
            "actor_kind": "human",
            "io_contracts": {"not_applicable": "A person reads a screen; no JSON is handed on."},
        }],
        "acceptance_scenarios": [{
            "for": "open-plant", "given": "a sold out plant", "when": "the shopper opens it",
            "then": "a notify action is offered",
        }],
    }


def design() -> dict:
    return {
        "test_spec": [{
            "name": "test_sold_out_plant_offers_notification", "target_dir": "unit_tests/shop/",
            "framework": "pytest", "type": "unit", "angle": "reachability",
            "proves_clause": st.CLAUSE, "code_file": "src/shop/availability.py",
        }],
        "test_design_authorship": {"step": "test-designer", "date": "2026-12-24"},
        "test_design_opened_files": ["src/shop/availability.py"],
    }


def owner_records() -> dict[str, dict]:
    return {
        "PLT-200.yaml": st.record("PLT-200", "L0", None, st.OWNER, title="Hear about restocks"),
        "PLT-200a.yaml": st.record("PLT-200a", "L1", "PLT-200", st.OWNER),
    }


def proposed_records(workspace: Path, role: str) -> dict[str, dict]:
    """The valid record proposal of a record role, built from the stored records."""
    if role == st.OWNER:
        return owner_records()
    extra = st.planned_fields() if role == st.ITPO else design()
    return {f"{i}.yaml": {**st.stored(workspace, i), "readiness": "reviewed", **extra}
            for i in st.L2_IDS}


def good_decision(role: str) -> dict:
    if role == st.TRIAGE:
        return {"route": "behavioral", "existing_acs": ["PLT-100a"], "parent_l1_id": "PLT-100a",
                "rationale": "Adds a case to an existing feature.", "anomalies": []}
    return {**st.classification(), "decision": "create", "extends": None}


def good_files(workspace: Path, role: str) -> dict[str, str]:
    """The valid file proposal (published name to full text) of a truth or record role."""
    if role == st.MOCK_DATA:
        data = st.dataset()
        data["version"] = 2
        data["entities"]["Plant"]["records"].append(
            {"id": "zz-plant", "name": "ZZ Plant", "stock": 3, "status": "low-stock"})
        return {"mock-data/plant-shop/catalog.mock.json": json.dumps(data)}
    if role == st.MOCKUP:
        return {f"mockups/plant-shop/{NEW_SCREEN}.mockup.json": json.dumps(st.mockup(NEW_SCREEN)),
                f"mockups/plant-shop/{NEW_SCREEN}.html": st.screen_html()}
    if role == st.FLOW:
        return {FLOW_PATH: json.dumps(flow())}
    return {name: yaml.safe_dump(data, sort_keys=False)
            for name, data in proposed_records(workspace, role).items()}


def good_parts(workspace: Path, role: str) -> tuple[dict, dict[str, str]]:
    """(output, contents) of the valid Claude reply of a new planning role."""
    if role in st.DECISION_ROLES:
        return good_decision(role), {}
    files = good_files(workspace, role)
    return {"files": list(files)}, files


#: The fields the test designer answers with; code writes them into the record (DK-900d-2-v).
_DESIGNED = ("test_spec", "test_design_opened_files", "file_findings", "file_findings_opened_files")


def designer_reply(workspace: Path, files: dict[str, str]) -> str:
    """The test designer's answer that asks for ``files``: per record what differs from the store.

    A field the designer does not own stays in the answer under its name, so that a rule against
    changing it still has something to refuse.
    """
    answer = []
    for name, text in files.items():
        ac_id, data = name.removesuffix(".yaml"), yaml.safe_load(text)
        path = workspace / st.STORE / f"{ac_id}.yaml"
        before = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
        fields = {key: value for key, value in data.items()
                  if key != "id" and (key not in before or before[key] != value)}
        fields.pop("test_design_authorship", None)
        needs = fields.get("it_requirements")
        if isinstance(needs, dict) and "reference_file_path" in needs:
            fields["reference_file_path"] = fields.pop("it_requirements")["reference_file_path"]
        for finding in fields.get("file_findings", []):
            if finding.get("decision") is None:
                finding.pop("decision", None)
        answer.append({"id": ac_id, **{key: [] for key in _DESIGNED}, **fields})
    return json.dumps({"records": answer, "anomalies": []}, default=str)


def _planner_writes_fields() -> bool:
    """True when the installed it-po answers with its fields (DK-900d-2-vi), not with files."""
    from kernel.standalone_agent.families.planning import family

    return family.STAGES["enrich"].form is not None


def yaml_roles() -> list[str]:
    """The roles below test that write their records' YAML themselves."""
    return [st.OWNER] if _planner_writes_fields() else [st.OWNER, st.ITPO]


def planner_reply(workspace: Path, files: dict[str, str]) -> str:
    """The technical planner's answer that asks for ``files``: per record what differs.

    A field the planner does not own, and a readiness other than the one code sets, stay in the
    answer, so that the rules against them still have something to refuse.
    """
    answer = []
    for name, text in files.items():
        ac_id, data = name.removesuffix(".yaml"), yaml.safe_load(text)
        stored = [path for path in (workspace / "docs/acceptance-criteria").rglob("*.yaml")
                  if path.stem == ac_id]
        before = yaml.safe_load(stored[0].read_text(encoding="utf-8")) if stored else {}
        assert set(before) <= set(data), f"{ac_id}: a removed field cannot be asked for"
        fields = {key: value for key, value in data.items()
                  if key != "id" and (key not in before or before[key] != value)}
        if fields.get("readiness") == "reviewed":
            del fields["readiness"]
        answer.append({"id": ac_id, **fields})
    return json.dumps({"records": answer, "anomalies": []}, default=str)


def reply_text(workspace: Path, role: str, parts: tuple[dict, dict[str, str]] | None = None) -> str:
    """The text of one Claude reply of a role; the valid one unless ``parts`` are given."""
    output, contents = parts or good_parts(workspace, role)
    if role == st.ITPO and _planner_writes_fields():
        return planner_reply(workspace, contents)
    return designer_reply(workspace, contents) if role == st.DESIGNER else reply(output, contents)


def _schema(name: str) -> dict:
    return st.read_json(st.SCHEMAS / name)


def _product_truth():
    if _SCRIPTS not in sys.path:
        sys.path.append(_SCRIPTS)
    import product_truth_checks
    import product_truth_contracts

    return product_truth_checks, product_truth_contracts


def _check_triage(out: Path, workspace: Path) -> None:
    data = st.read_json(out / DECISION_FILE)
    jsonschema.validate(data, _schema("ac-triage-output.schema.json"))
    ids = {p.stem for p in (workspace / st.STORE).glob("*.yaml")}
    assert set(data["existing_acs"]) <= ids, "triage named a criterion that is not stored"
    if data["route"] == "behavioral":
        assert st.stored(workspace, data["parent_l1_id"])["level"] == "L1"
    else:
        assert data["parent_l1_id"] is None


def _check_classification(out: Path, workspace: Path) -> None:
    checks, _ = _product_truth()
    data = st.read_json(out / DECISION_FILE)
    jsonschema.validate(data, _schema("pt-classifier-output.schema.json"))
    wanted = data["expected"]
    combo = (wanted["needs_flow"], wanted["needs_mock_data"], wanted["needs_mockup"])
    assert checks.OUTCOME_BY_COMBO.get(combo) == data["outcome"]
    needs = zip((st.FLOW, st.MOCK_DATA, st.MOCKUP), combo, strict=True)
    assert set(data["dispatch"]) == {role for role, needed in needs if needed}
    assert data["component"] == st.COMPONENT and set(data["entities"]) <= {"Plant"}
    assert data["request"] == st.REQUEST


def _one(out: Path, suffix: str) -> tuple[str, dict]:
    names = [n for n in published(out) if n.endswith(suffix)]
    assert len(names) == 1, published(out)
    return names[0], st.read_json(out / names[0])


def _check_dataset(out: Path, workspace: Path) -> None:
    checks, _ = _product_truth()
    name, data = _one(out, ".mock.json")
    jsonschema.validate(data, _schema("mock-data.schema.json"))
    assert published(out) == [name] == ["mock-data/plant-shop/catalog.mock.json"], (
        "the classification says extend: the one canonical dataset grows in place")
    errors: list[str] = []
    checks._check_mock_invariants(data, errors, [])
    assert errors == []
    after = {r["id"]: r for r in data["entities"]["Plant"]["records"]}
    for before in st.PROTOTYPE_RECORDS:
        assert after.get(before["id"]) == before, "an approved record was changed or lost"


def _check_mockup(out: Path, workspace: Path) -> None:
    name, data = _one(out, ".mockup.json")
    jsonschema.validate(data, _schema("mockup.schema.json"))
    assert name == f"mockups/{data['id']}.mockup.json" and data["mock_data_ref"] == st.DATASET
    assert set(data["entities"]) <= {"Plant"} and data["entities"]
    html = (out / name).parent / data["renders"]
    assert html.is_file(), "the rendering the screen names was not proposed"
    text = html.read_text(encoding="utf-8")
    assert any(r["name"] in text for r in st.PROTOTYPE_RECORDS), "no approved record on screen"


def _check_flow(out: Path, workspace: Path) -> None:
    checks, contracts = _product_truth()
    name, data = _one(out, ".flow.json")
    assert published(out) == [name] and name == f"flows/{data['id']}.flow.json"
    jsonschema.validate(data, _schema("flow.schema.json"))
    errors: list[str] = []
    checks._check_flow(data, set(), errors, [])
    checks.check_mock_data_ref({data["id"]: data}, {st.DATASET: st.dataset()}, errors)
    errors += contracts.check_contracts({data["id"]: data}, workspace)["errors"]
    assert errors == [], errors
    assert data["mock_data_ref"] == st.DATASET
    nodes = data["steps"] + data.get("branches", [])
    assert {s["for"] for s in data["acceptance_scenarios"]} == {n["id"] for n in nodes}
    assert {n["screen"] for n in nodes if n.get("screen")} <= {st.SCREEN}


def _records(out: Path) -> dict[str, dict]:
    schema = st.read_json(st.ROOT / "config" / "ac_store_schema.json")
    records = {}
    for name in published(out):
        data = yaml.safe_load((out / name).read_text(encoding="utf-8"))
        jsonschema.validate(data, schema)
        assert name == f"{data['id']}.yaml"
        records[data["id"]] = data
    assert records
    return records


def _check_owner(out: Path, workspace: Path) -> None:
    records = _records(out)
    existing = {p.stem for p in (workspace / st.STORE).glob("*.yaml")}
    assert not records.keys() & existing, "a stored record was proposed again"
    for data in records.values():
        assert data["level"] in ("L0", "L1") and data["readiness"] == "draft"
        assert data["component"] == st.COMPONENT and data["origin_agent"] == st.OWNER
        if data["level"] == "L1":
            parents = [p for p in data["depends_on"] if p in records or p in existing]
            assert parents, "an L1 must hang under an L0 that exists or is proposed"


def _enriched(out: Path, workspace: Path, added: tuple[str, ...]) -> dict[str, dict]:
    """The handed-over records, every stored field kept except readiness and ``added``."""
    records = _records(out)
    assert sorted(records) == list(st.L2_IDS)
    for ac_id, data in records.items():
        before = st.stored(workspace, ac_id)
        for key, value in before.items():
            if key != "readiness" and key not in added:
                assert data.get(key) == value, f"{ac_id}: {key} was changed"
        assert data["readiness"] != "approved"
    return records


def _check_enrichment(out: Path, workspace: Path) -> None:
    for data in _enriched(out, workspace, ()).values():
        assert data["assigned_agent"]
        assert data.get("test_required") is False or data["test_intent"]
        assert "test_spec" not in data and "test_design_authorship" not in data


def _check_design(out: Path, workspace: Path) -> None:
    for data in _enriched(out, workspace, ()).values():
        needed = {e["clause"] for e in data["test_intent"] if e["needs_test"]}
        assert {e["proves_clause"] for e in data["test_spec"]} == needed
        assert data["test_design_authorship"]["step"] == st.DESIGNER
        opened = data["test_design_opened_files"]
        assert opened and all((workspace / p).is_file() for p in opened)
        assert all(e["name"].startswith("test_") and e["code_file"] in opened
                   for e in data["test_spec"])


def _check_ba(out: Path, workspace: Path) -> None:
    assert published(out) == BA_FILES
    records = {}
    for name in BA_FILES:
        records[name] = yaml.safe_load((out / name).read_text(encoding="utf-8"))
        day = records[name].pop("created")
        for entry in records[name]["product_truth"]:
            assert entry["asof"] == day
            entry["asof"] = BA_DIGEST_DAY
    text = json.dumps(records, sort_keys=True, default=str)
    assert hashlib.sha256(text.encode()).hexdigest() == BA_DIGEST, "the BA's records changed"


_CHECKS = {
    st.TRIAGE: _check_triage, st.CLASSIFIER: _check_classification,
    st.MOCK_DATA: _check_dataset, st.MOCKUP: _check_mockup, st.FLOW: _check_flow,
    st.OWNER: _check_owner, st.ITPO: _check_enrichment, st.DESIGNER: _check_design,
    st.BA: _check_ba,
}


def check_result(role: str, out: Path, workspace: Path) -> None:
    """The role-specific check of everything published under ``out``."""
    _CHECKS[role](out, workspace)
