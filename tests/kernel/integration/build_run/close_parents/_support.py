"""A workspace whose requirement has parents, siblings and, when asked, product-truth flows.

MODULE: tests.kernel.integration.build_run.close_parents._support
GOAL: Build the repository the build run closes parents in: the built UXP-920a-1, its sibling
    UXP-920a-2, their parent UXP-920a, the grandparent UXP-920, and beside them UXP-930, which
    could be closed too but is not above the built record.
BUSINESS CONTEXT: ACD-600c-3 on the build route. Records are written with ``yaml.safe_dump`` and
    the derived product-truth data by the real generator, so the run meets real files.
ARCHITECTURE: Not a test module. Extends the DK-900b-1 project of ``build_run._support``. What the
    coder must provide:

    - the ``mark_done`` step's output keeps mark_done's key ``parents``
      (``{closed, not_closed, error}``, entries as ACD-600c-2 states them);
    - every file the step changes (record, closed parents, flows, index.json) is written into the
      workspace with ``tree.Ledger.write`` under the node ``mark_done``, so a commit holds it, a
      cancel takes it back and a killed process leaves nothing it cannot recognise.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import yaml

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

BUILT = _answers.AC_ID
SIBLING, PARENT, GOAL = "UXP-920a-2", "UXP-920a", "UXP-920"
ELSEWHERE, ELSEWHERE_CHILD = "UXP-930", "UXP-930a"
STORE = f"docs/acceptance-criteria/{_answers.COMPONENT}"
TRUTH = "docs/product-truth"
INDEX = f"{TRUTH}/index.json"
FLOW = f"{TRUTH}/flows/shop/buy-a-plant.flow.json"
OTHER_FLOW = f"{TRUTH}/flows/shop/water-a-plant.flow.json"
_REPO = Path(__file__).resolve().parents[5]


def path_of(ac_id: str) -> str:
    return f"{STORE}/{ac_id}.yaml"


def _record(ac_id: str, level: str, work_status: str, children: tuple = ()) -> dict[str, Any]:
    return {"id": ac_id, "title": f"Requirement {ac_id}", "component": _answers.COMPONENT,
            "components": [_answers.COMPONENT], "level": level, "status": "active",
            "readiness": "approved", "work_status": work_status, "criteria": "Plants are sold.\n",
            "depends_on": [], "covered_by": list(children), "implemented_by": []}


def _proof(ac_id: str, passes: bool = True) -> str:
    """A test linked to one record; the tag is assembled so this repository never reads it."""
    name = ac_id.lower().replace("-", "_")
    return f"def test_{name}():\n    # covers: {ac_id}\n    assert {passes}\n"


def _flow(name: str, steps: list[tuple[str, str]]) -> dict[str, Any]:
    return {"id": f"shop/{name}", "component": _answers.COMPONENT, "product": "Shop",
            "name": name, "level": "journey", "summary": f"The customer may {name}.",
            "kind": "user", "source": "real", "status": "active", "readiness": "approved",
            "version": 1, "entities": [],
            "steps": [{"id": step, "label": step, "order": number, "implements": [ac_id]}
                      for number, (step, ac_id) in enumerate(steps, 1)]}


def generator(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the workspace's own product-truth generator, the one its commit check mirrors."""
    script = root / TRUTH / "scripts" / "generate_product_truth.py"
    return subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True,
                          encoding="utf-8", errors="replace", check=False, timeout=300)


def _add_flows(root: Path) -> None:
    shutil.copytree(_REPO / TRUTH / "scripts", root / TRUTH / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__"))
    flows = {FLOW: _flow("buy-a-plant", [("see-badge", BUILT), ("buy", PARENT)]),
             OTHER_FLOW: _flow("water-a-plant", [("water", ELSEWHERE_CHILD)])}
    artifacts = []
    for path, flow in flows.items():
        sup._put(root / path, json.dumps(flow, indent=2) + "\n")
        artifacts.append({"id": flow["id"], "type": "flow", "title": flow["name"],
                          "component": flow["component"], "path": path.removeprefix(f"{TRUTH}/")})
    sup._put(root / INDEX, json.dumps({"artifacts": artifacts, "entity_registry": []}) + "\n")
    made = generator(root)
    assert made.returncode == 0, made.stdout + made.stderr


def make(install: Path, base: Path, *, sibling: str = "done", parent_level: str = "L1",
         parent_test: str | None = None, flows: bool = False) -> sup.Project:
    """A project whose UXP-920a-1 is the requirement to build.

    ``sibling`` is UXP-920a-2's work_status. ``parent_test`` adds a test of UXP-920a's own:
    ``failing`` is one that does not prove it.
    """
    records = (_record(SIBLING, "L2", sibling), _record(PARENT, parent_level, "todo",
               (BUILT, SIBLING)), _record(GOAL, "L0", "todo", (PARENT,)),
               _record(ELSEWHERE_CHILD, "L1", "done"),
               _record(ELSEWHERE, "L0", "todo", (ELSEWHERE_CHILD,)))
    project = sup.make_project(install, base, others=records)
    root = project.workspace
    proofs = [_proof(SIBLING), _proof(ELSEWHERE_CHILD)]
    if parent_test:
        proofs.append(_proof(PARENT, passes=parent_test != "failing"))
    sup._put(root / "unit_tests" / "test_proofs.py", "\n\n".join(proofs))
    if flows:
        _add_flows(root)
    sup.git(root, "add", "-A")
    sup.git(root, "commit", "-q", "-m", "proofs and flows")
    sup.git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert sup.git(root, "status", "--porcelain") == ""
    return project


def committed(project: sup.Project) -> list[str]:
    """The paths of every call of the commit step, repeats kept."""
    return [path for call in project.step_calls("commit_changes") for path in call["paths"]]


def commit_paths(project: sup.Project) -> set[str]:
    """What the run's one commit holds according to git."""
    return set(sup.git(project.workspace, "diff", "--name-only", "HEAD^", "HEAD").split("\n")) - {""}


def built_paths(project: sup.Project) -> set[str]:
    """What the run commits for the built requirement alone."""
    (entry,) = sorted((project.workspace / "changelogs").glob("*.md"))
    return {_answers.SOURCE_PATH, _answers.TEST_PATH, f"changelogs/{entry.name}", path_of(BUILT)}


def in_head(project: sup.Project, path: str) -> str:
    return sup.git(project.workspace, "show", f"HEAD:{path}")


def status_in_head(project: sup.Project, ac_id: str) -> str:
    return yaml.safe_load(in_head(project, path_of(ac_id)))["work_status"]


def parents(project: sup.Project) -> dict[str, Any]:
    """The roll-up part of the mark_done step's result."""
    output = project.step("mark_done").output
    assert "parents" in output, output
    return output["parents"]


def assert_truth_is_current(project: sup.Project) -> None:
    """What the commit holds is what the generator derives from it."""
    assert sup.git(project.workspace, "status", "--porcelain") == ""
    check = generator(project.workspace, "--check")
    assert check.returncode == 0, check.stdout + check.stderr
