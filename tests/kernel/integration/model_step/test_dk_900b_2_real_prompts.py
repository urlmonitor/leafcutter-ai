"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_real_prompts
GOAL: The real prompt of each route step, built from this repository's records, fits the
    step's shipped allowance.
BUSINESS CONTEXT: DK-900b-2. A test that only repeated the configured numbers passed while
    normal steps were refused.
ARCHITECTURE: Real admission over a real install, counted by the claude rule; no provider
    runs. Roles that need no input file are admitted on the checkout itself; the others on a
    temporary copy of what they read, so nothing is written into the repository. Not covered:
    review (its prompt is the change at hand; the fitting tests cover it) and triage and
    classify, which fit only once the planning lane's decisions.py is merged.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

from kernel.graphs.model_step_settings import load_step_settings
from kernel.standalone_agent import providers, runner
from kernel.standalone_agent.families.planning import existing
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[4]
RECORDS = ROOT / "docs/acceptance-criteria"
TRUTH = "docs/product-truth"
REQUEST = "Show which role ran in the receipt of a standalone build."
BUILD_RECORD = "DK-900b-2"
TARGETS = ["kernel/graphs/model_step.py", "kernel/standalone_agent/providers.py"]
TESTS = ["tests/kernel/integration/model_step/test_dk_900b_2_i_allowance_stop.py"]
BA_GOAL, BA_PARENT, BA_FLOW = "DK-700", "DK-700a", "leafcutter/standalone-agent-execution"
#: (component, entity, flow extended, dataset): code journeys and, for screens, a UI journey.
KERNEL = ("decision-kernel", "GraphNodeRun", "leafcutter/standalone-build-pair",
          "leafcutter/standalone-agent-runner")
SHOP = ("ux-prototyping", "Order", "fern-and-fig/track-an-order", "fern-and-fig/catalog")
ITPO_RECORDS = ["ACD-1600g-5"]
DESIGN_RECORDS = ["BO-4700b-2"]


def _record_path(ac_id: str) -> Path:
    (found,) = RECORDS.rglob(f"{ac_id}.yaml")
    return found


def _record(ac_id: str) -> dict:
    return yaml.safe_load(_record_path(ac_id).read_text(encoding="utf-8"))


def _copy(workspace: Path, *paths: Path) -> None:
    for path in paths:
        target = workspace / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def _truth_workspace(tmp_path: Path) -> Path:
    """The product-truth store, the design sources it is drawn from and the record index."""
    workspace = tmp_path / "truth"
    shutil.copytree(ROOT / TRUTH, workspace / TRUTH)
    context = ROOT / existing.UI_CONTEXT
    pointed = existing._pointed(context.read_text(encoding="utf-8"))
    _copy(workspace, context, RECORDS / "index.yaml", _record_path(BA_GOAL),
          _record_path(BA_PARENT),
          *(ROOT / name for name in pointed if (ROOT / name).is_file()))
    return workspace


def _classification(workspace: Path, journey: tuple[str, str, str, str]) -> str:
    component, entity, extends, _ = journey
    put = workspace / "classification.json"
    put.write_text(json.dumps({
        "request": REQUEST,
        "expected": {"needs_flow": True, "needs_mock_data": True, "needs_mockup": True},
        "outcome": "full-set", "reason": "Measurement.", "builds_with": [],
        "component": component, "entities": [entity], "decision": "extend", "extends": extends,
        "dispatch": ["flow-author", "mock-data-author", "mockup-author"], "anomalies": []}),
        encoding="utf-8")
    return put.name


def _handoff(from_role: str, ids: list[str]) -> dict:
    return {"from_role": from_role, "records": [
        {"id": i, "sha256": "sha256:" + hashlib.sha256(_record_path(i).read_bytes()).hexdigest()}
        for i in ids]}


def _direct(role: str, **fields) -> tuple[Path, dict]:
    return ROOT, {"role": role, **fields}


def _build_step(role: str, **fields):
    record = _record(BUILD_RECORD)
    return _direct(
        role, ac=BUILD_RECORD, component=record["component"], criteria=record["criteria"],
        targets=TARGETS, goal=json.dumps(record, default=str, indent=2), **fields)


def _truth_step(tmp_path: Path, role: str, journey=KERNEL, *, dataset: bool = False):
    workspace = _truth_workspace(tmp_path)
    fields = {"mock_data": journey[3]} if dataset else {}
    return workspace, {
        "role": role, "request": REQUEST,
        "classification": _classification(workspace, journey), **fields}


def _ba_step(tmp_path: Path):
    workspace = _truth_workspace(tmp_path)
    flow = json.loads(
        (ROOT / TRUTH / f"flows/{BA_FLOW}.flow.json").read_text(encoding="utf-8"))
    return workspace, {
        "role": "business-analyst", "parent": BA_PARENT, "flow": BA_FLOW,
        "nodes": [step["id"] for step in flow["steps"]], "mock_data": KERNEL[3]}


def _record_step(tmp_path: Path, role: str, from_role: str, ids: list[str]):
    workspace = tmp_path / "records"
    declared = [ROOT / item["path"] for i in ids for item in _record(i).get("declared_files", [])]
    _copy(workspace, RECORDS / "index.yaml", *(_record_path(i) for i in ids),
          *(path for path in declared if path.is_file()))
    fields = {"role": role, "handoff": _handoff(from_role, ids)}
    if role == "test-designer":
        # DK-900d-1-x: the tests the pre-pass finds, and their helpers, are part of the prompt.
        for entry in json.loads(_pre_pass(ROOT, ids))["records"]:
            for test in entry.get("existing_tests", []):
                _copy(workspace, *(ROOT / name for name in [test["path"], *test["helpers"]]))
        (workspace / "pre-pass.json").write_bytes(_pre_pass(workspace, ids))
        fields["pre_pass_report"] = "pre-pass.json"
    return workspace, fields


def _pre_pass(root: Path, ids: list[str]) -> bytes:
    """The real pre-pass report over ``root``; admission takes it again over the same tree."""
    report = subprocess.run(
        [sys.executable, str(ROOT / "scripts/ac_store/design_prepass.py"), "--ids",
         ",".join(ids), "--store-root", str(root / "docs/acceptance-criteria"),
         "--repo-root", str(root)],
        capture_output=True, timeout=600, check=True)
    return report.stdout


STEPS = {
    "author_po": lambda _: _direct(
        "product-owner", request=REQUEST, component="build-orchestration"),
    "author_mockdata": lambda tmp: _truth_step(tmp, "mock-data-author"),
    "author_mockup": lambda tmp: _truth_step(tmp, "mockup-author", SHOP, dataset=True),
    "author_flow": lambda tmp: _truth_step(tmp, "flow-author", dataset=True),
    "author_ba": _ba_step,
    "author_itpo": lambda tmp: _record_step(tmp, "it-po", "business-analyst", ITPO_RECORDS),
    "author_test_design": lambda tmp: _record_step(tmp, "test-designer", "it-po", DESIGN_RECORDS),
    "write_failing_tests": lambda _: _build_step("test-writer"),
    "implement": lambda _: _build_step("python-coder", supplied_tests=TESTS),
    "prepare_wrong_versions": lambda _: _direct(
        "test-breaker", work_key=BUILD_RECORD, requirement_ids=[BUILD_RECORD],
        wrong_versions=[{"name": "the gate always allows", "files": TARGETS[:1]}]),
}


@pytest.mark.parametrize("step_id", STEPS)
def test_the_real_prompt_of_the_step_fits_its_allowance(
        step_id, tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: reachability
    workspace, fields = STEPS[step_id](tmp_path)
    assignment = {
        "goal": f"## request\n{REQUEST}", **fields,
        "role_policy": {"read_roots": ["."], "write_mode": "proposal-only"},
        "limits": {"reads": 5000, "tokens": 2_000_000, "seconds": 900},
    }
    admitted = runner.admit_assignment(
        assignment, workspace=workspace, install_root=deployed,
        output_dir=workspace / "results")
    inputs = runner._FAMILIES[admitted.profile.family].provider_inputs(admitted)
    settings = load_step_settings(step_id)

    measured, _ = providers.count_context(
        "claude", providers._prompt_text(admitted.profile, inputs),
        overhead_tokens=settings.overhead_tokens)

    assert measured <= settings.allowance_tokens <= 120_000, (step_id, measured)
