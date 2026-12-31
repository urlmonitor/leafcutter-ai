"""
MODULE: tests.kernel.integration.planning_run.review._seeds
GOAL: Projects whose stores hold what a scenario of the review needs, and a killed drive.
BUSINESS CONTEXT: DK-900d-1. The review's defects only show on stores the plain fixture does
    not hold: an existing child, a generator, a flow with many steps.
ARCHITECTURE: Not a test module. A seed changes a copy of the consumer folder before the
    project's repository is made from it, so what it adds is committed.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.kernel.integration.planning_run import _support as sup

FEATURE = "docs/acceptance-criteria/ux-prototyping/UXP-920-plant-availability"
FLOW_FILE = f"docs/product-truth/flows/{sup.FLOW}.flow.json"
ORIGINAL = "Given a stored rule,\nWhen it is used,\nThen the ORIGINAL TEXT holds."


def stored_child(root: Path) -> None:
    """UXP-920a gets one stored, approved, built child."""
    parent = root / FEATURE / "UXP-920a.yaml"
    data = yaml.safe_load(parent.read_text(encoding="utf-8"))
    child = {**data, "id": "UXP-920a-1", "level": "L2", "title": "The existing requirement",
             "readiness": "approved", "work_status": "done", "priority": "high",
             "depends_on": ["UXP-920a"], "covered_by": [],
             "implemented_by": ["src/shop/availability.py"], "criteria": ORIGINAL,
             "origin_agent": "business-analyst", "assigned_agent": "python-coder",
             "test_required": False, "test_rationale": "recorded"}
    _write(root / FEATURE / "UXP-920a-1.yaml", yaml.safe_dump(child, sort_keys=False))
    data["covered_by"] = ["UXP-920a-1"]
    _write(parent, yaml.safe_dump(data, sort_keys=False))


def generator(root: Path) -> None:
    """A product-truth generator that changes nothing."""
    _write(root / "docs/product-truth/scripts/generate_product_truth.py",
           "import sys\nsys.exit(0)\n")


def six_steps(root: Path) -> None:
    """The flow gets six steps, each with its acceptance scenario."""
    path = root / FLOW_FILE
    flow = json.loads(path.read_text(encoding="utf-8"))
    step = next(item for item in flow["steps"] if item["id"] == "detail")
    scenario = next(item for item in flow["acceptance_scenarios"] if item["for"] == "detail")
    for number in range(6 - len(flow["steps"])):
        flow["steps"].append({**copy.deepcopy(step), "id": f"extra{number}"})
        flow["acceptance_scenarios"].append({**scenario, "for": f"extra{number}"})
    _write(path, json.dumps(flow, indent=2))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def seeded(install, tmp_path, monkeypatch) -> Callable[..., sup.Project]:
    """Make a project whose committed stores were changed by ``seed``."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)

    def make(*seeds: Callable[[Path], None]) -> sup.Project:
        consumer = tmp_path / "seed-consumer"
        shutil.copytree(sup.CONSUMER, consumer)
        for seed in seeds:
            seed(consumer)
        monkeypatch.setattr(sup, "CONSUMER", consumer)
        return sup.make_project(install, tmp_path)

    return make


_KILL = '''
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
sys.path.append(sys.argv[1])
from tests.kernel.integration.planning_run import _answers
from kernel.standalone_agent.families.planning import family
family.STAGES.update(_answers.replacements(family))
from kernel.graphs import plan_feature, runtime
real = runtime.run_code_step
def die(script, args, **keywords):
    if "requirement_rule_check" in str(script):
        os._exit(9)
    return real(script, args, **keywords)
runtime.run_code_step = die
plan_feature.resume_planning_run(
    sys.argv[3], {"gate_id": "gate_mockdata", "action": "approve"},
    install_root=Path(sys.argv[2]))
'''


def killed_in_check(project: sup.Project) -> int:
    """Approve the first gate in another process that dies during the next check."""
    driver = project.workspace.parent / "kill.py"
    _write(driver, _KILL)
    env = {key: value for key, value in os.environ.items()
           if key != "LEAFCUTTER_KERNEL_RUN_ROOT"}
    done = subprocess.run(
        [sys.executable, str(driver), str(sup.ROOT), str(project.install), sup.RUN_ID],
        capture_output=True, encoding="utf-8", errors="replace", env=env, check=False,
        timeout=600)
    assert done.returncode == 9, done.stderr[-2000:]
    return done.returncode


def person_edits(project: sup.Project, monkeypatch: Any, path: Path, new: Path) -> None:
    """A person edits one store file and creates another while the next rule check runs."""
    from kernel.graphs import runtime

    real = runtime.run_code_step

    def spy(script: Path, arguments: list[str], **keywords: Any) -> Any:
        if "requirement_rule_check" in str(script):
            _write(path, path.read_text(encoding="utf-8") + "# two hours of my work\n")
            _write(new, "a person's new file\n")
        return real(script, arguments, **keywords)

    monkeypatch.setattr(runtime, "run_code_step", spy)
