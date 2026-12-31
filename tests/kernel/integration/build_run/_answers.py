"""The plant-shop requirement of build run gr-build-0301 and the recorded answers of its four roles.

Loaded by the tests and, by file path, by ``_driver.py``: it imports nothing from ``tests``.

The test writer and the coder go through the real ``run_assignment`` (real admission and real
output checks); only their offline author is replaced. ``pr-reviewer`` and ``test-breaker`` cannot
run on their own in this build, so they are answered at the ``run_assignment`` boundary.
"""

from __future__ import annotations

import json

AC_ID = "UXP-920a-1"
COMPONENT = "ui_experience"
BRANCH = f"ac/{AC_ID}"
RECORD_PATH = f"docs/acceptance-criteria/{COMPONENT}/{AC_ID}.yaml"
SOURCE_PATH = "scripts/x.py"
TEST_PATH = "unit_tests/test_x.py"
TOTAL_CHECKS = 6
ROLES = ("test-writer", "python-coder", "pr-reviewer", "test-breaker")
NOT_STANDALONE = ("pr-reviewer", "test-breaker")

CRITERIA = ("Given a plant with no stock,\nWhen the badge is read,\n"
            "Then it shows out-of-stock and a stocked plant shows in-stock.\n")
SOLD_OUT = "report in stock for a sold-out plant"
STOCKED = "report out of stock for a stocked plant"
BEFORE = 'def availability(stock):\n    return "in-stock"\n'
AFTER = 'def availability(stock):\n    return "in-stock" if stock > 0 else "out-of-stock"\n'
WRONG = {
    SOLD_OUT: ('"in-stock" if stock > 0 else "out-of-stock"', '"in-stock"'),
    STOCKED: ('"in-stock" if stock > 0 else "out-of-stock"', '"out-of-stock"'),
}
TEST_NAMES = ("test_sold_out_plant_shows_out_of_stock_badge",
              "test_stocked_plant_shows_in_stock_badge",
              "test_badge_is_a_word_the_shop_knows")

RECORD = {
    "id": AC_ID, "title": "A plant shows whether it can be bought", "component": COMPONENT,
    "components": [COMPONENT], "level": "L2", "status": "active", "readiness": "approved",
    "work_status": "todo", "priority": "high", "assigned_agent": "python-coder",
    "criteria": CRITERIA, "depends_on": [], "covered_by": [], "implemented_by": [],
    "declared_files": [{"path": SOURCE_PATH, "state": "existing"}],
    "test_spec": [
        {"name": TEST_NAMES[0], "target_dir": "unit_tests/", "framework": "pytest",
         "angle": "criterion", "must_catch": [SOLD_OUT]},
        {"name": TEST_NAMES[1], "target_dir": "unit_tests/", "framework": "pytest",
         "angle": "discrimination", "must_catch": [STOCKED]},
    ],
}

_HEADER = f'''"""Badge tests of {AC_ID}."""

import importlib.util
from pathlib import Path


def badge(stock):
    path = Path(__file__).resolve().parents[1] / "{SOURCE_PATH}"
    spec = importlib.util.spec_from_file_location("x", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.availability(stock)
'''


def test_file(kind: str) -> str:
    """The proposed test file.

    ``red``: the sold-out test fails on the unchanged code. ``green``: all three already pass.
    ``untagged``: all three pass and carry no ``# covers:`` tag, so the red gate answers another
    reason of its own.
    """
    bodies = ['assert badge(0) == "out-of-stock"' if kind == "red" else 'assert badge(1) == "in-stock"',
              'assert badge(3) == "in-stock"', 'assert badge(2) in ("in-stock", "out-of-stock")']
    parts = [_HEADER]
    for name, body in list(zip(TEST_NAMES, bodies, strict=True))[: 2 if kind == "red" else 3]:
        tag = "" if kind == "untagged" else f"    # covers: {AC_ID}\n    # angle: criterion\n"
        parts.append(f"def {name}():\n{tag}    {body}\n")
    return "\n\n".join(parts)


def distinct_usage(number: int) -> dict[str, int]:
    """Usage of the ``number``-th specialist call: no two sums of these collide."""
    return {"input_tokens": 1000 * number + 7, "output_tokens": 100 * number + 3,
            "cache_write_tokens": 10 * number, "cache_read_tokens": 20 * number, "calls": 1}


def _stand_in_payload(role: str) -> tuple[str, dict]:
    """The answers of the two roles without a standalone runner, in the shapes their readers take."""
    if role == "pr-reviewer":
        # fast-lane-ship.js REVIEW_SCHEMA
        return "review-verdict@1", {
            "verdict_obtained": True, "high_findings": [], "medium_findings": [],
            "low_suppressed_count": 0, "message": "no finding"}
    # the reply wrong_version_gate.py finish reads on stdin
    return "wrong-version-reply@1", {"work_key": AC_ID, "entries": [
        {"name": name, "status": "prepared",
         "replacements": [{"path": SOURCE_PATH, "old": old, "new": new}]}
        for name, (old, new) in WRONG.items()]}


def install(setattr_, calls: list, usage: list, *, tests: str = "red",
            declare_roles: bool = True) -> None:
    """Replace the two offline authors and the two missing roles, recording every call.

    ``declare_roles=False`` leaves the build as it is today: the two roles are not runnable.
    """
    from kernel.contracts.capability import CapabilityResult, Usage
    from kernel.contracts.enums import ResultStatus
    from kernel.standalone_agent import graph_node, runner
    from kernel.standalone_agent.families import build_authors
    from kernel.standalone_agent.families.build_case import ProposedFile
    from kernel.standalone_agent.invocation import new_invocation

    supported = tuple(r for r in runner.SUPPORTED_ROLES if r not in NOT_STANDALONE)
    setattr_(runner, "SUPPORTED_ROLES",
             (*supported, *NOT_STANDALONE) if declare_roles else supported)

    def author(profile, case):
        unobserved = {"available": False, "command": "python -m pytest " + TEST_PATH,
                      "report": None, "summary": None}
        if profile.writes == "new-tests":
            name, text = TEST_PATH, test_file(tests)
            payload = {"tests": [name], "red_evidence": unobserved}
        else:
            name, text = SOURCE_PATH, f"# {AC_ID}\n" + AFTER
            payload = {"files": [name], "consumed_tests": list(case.supplied_tests),
                       "evidence": unobserved}
        spent = Usage(provider="native", model_id="scripted-offline", calls=0)
        return payload, [ProposedFile(name, text)], spent

    setattr_(build_authors, "scripted", author)
    real = graph_node.run_assignment

    def recorded(assignment, **parameters):
        calls.append(json.loads(json.dumps(assignment)))
        role = assignment["role"]
        usage.append(distinct_usage(len(calls)))
        spent = Usage.model_validate({"provider": "host", **usage[-1]})
        if role not in NOT_STANDALONE:
            invocation, result = real(assignment, **parameters)
            return invocation, result.model_copy(update={"usage": [spent]})
        schema, payload = _stand_in_payload(role)
        invocation = new_invocation(f"build.{role}", "standalone-build-input@1", {"ac": AC_ID})
        return invocation, CapabilityResult(
            invocation_id=invocation.id, work_item_id=invocation.work_item_id,
            status=ResultStatus.COMPLETED, output_schema_id=schema, output_payload=payload,
            usage=[spent],
            diagnostics={"precall_tokens": 1, "precall_provenance": "estimated"})

    setattr_(graph_node, "run_assignment", recorded)
