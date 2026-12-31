"""
MODULE: tests.kernel.integration.planning_run._answers
GOAL: The answers the scripted provider gives in these tests where its own offline stand-in
    cannot drive the scenario.
BUSINESS CONTEXT: DK-900d-1. The runner, its checks and its publication stay real; only the
    recorded answer of a stand-in is changed.
ARCHITECTURE: No kernel import, so the installed-copy driver can load this file by path and apply
    it to the installed planning family. ``replacements`` returns entries for ``family.STAGES``.

Why each stand-in is changed (checked against PR #1636):
    triage    answers only 'behavioral' or 'strategic' from what is stored; a test picks the route.
    classify  always answers 'none', so it cannot produce any product-truth stage.
    features  omits 'priority', which the repository's requirement-store check requires.
    enrich    declares no file, so the test designer has nothing to open.
    design    proposes no 'reachability' entry, which the store check requires of a design.
"""

from __future__ import annotations

from typing import Any

import yaml

REQUEST = "Let a shopper be told when a sold out plant is back."
COMPONENT = "ux-prototyping"
CATALOG = "fern-and-fig/catalog"
SOURCE_FILE = "src/shop/availability.py"
TRIAGE_MARK = "TRIAGE-RATIONALE-MARK"
MOCK_DATA_ONLY = (False, True, False)
FULL_SET = (True, True, True)
NOTHING = (False, False, False)
OUTCOMES = {
    (True, True, True): "full-set", (True, False, False): "full-set",
    (False, True, True): "mockup+data", (False, False, True): "mockup-only",
    (False, True, False): "mock-data-only", (False, False, False): "none",
}
_NEEDS = ("needs_flow", "needs_mock_data", "needs_mockup")
_AUTHORS = ("flow-author", "mock-data-author", "mockup-author")


def classification(needs: tuple[bool, bool, bool], request: str = REQUEST) -> dict[str, Any]:
    """One consistent answer of the classifier; ``needs`` is (flow, mock data, mockup)."""
    return {
        "request": request, "expected": dict(zip(_NEEDS, needs, strict=True)),
        "outcome": OUTCOMES[needs], "reason": "Recorded classification.", "builds_with": [],
        "component": COMPONENT, "entities": ["Plant"], "decision": "extend", "extends": CATALOG,
        "dispatch": [role for need, role in zip(needs, _AUTHORS, strict=True) if need],
        "anomalies": [],
    }


def _records(files: dict[str, str], change: Any) -> dict[str, str]:
    """Apply ``change`` to every proposed record."""
    out = {}
    for name, text in files.items():
        data = yaml.safe_load(text)
        change(data)
        out[name] = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return out


def _with_priority(data: dict[str, Any]) -> None:
    data["priority"] = "medium"


def _with_source_file(data: dict[str, Any]) -> None:
    data["declared_files"] = [{"path": SOURCE_FILE, "state": "existing"}]
    if data.get("assigned_agent"):
        data["assigned_agent"] = "python-coder"  # the specialist of a .py file


def _with_reachability(data: dict[str, Any]) -> None:
    for entry in data.get("test_spec", []):
        entry["angle"] = "reachability"


def replacements(family: Any, *, route: str = "strategic",
                 needs: tuple[bool, bool, bool] = MOCK_DATA_ONLY) -> dict[str, Any]:
    """The changed stages of ``family.STAGES`` for one scenario."""
    stages = dict(family.STAGES)

    def triage(case: Any) -> dict[str, Any]:
        behavioral = route == "behavioral"
        return {
            "route": route,
            "existing_acs": ["UXP-920a"] if route in ("behavioral", "covered") else [],
            "parent_l1_id": "UXP-920a" if behavioral else None,
            "rationale": TRIAGE_MARK, "anomalies": [],
        }

    def classify(case: Any) -> dict[str, Any]:
        return classification(needs, case.facts["request"])

    def changed(name: str, change: Any) -> Any:
        real = stages[name].stand_in
        return lambda case: _records(real(case), change)

    swaps = {
        "triage": triage, "classify": classify,
        "features": changed("features", _with_priority),
        "enrich": changed("enrich", _with_source_file),
        "design": changed("design", _with_reachability),
    }
    return {name: stages[name]._replace(stand_in=stand_in) for name, stand_in in swaps.items()}
