"""
MODULE: tests.kernel.integration.planning_run.first_draft.test_dk_900d_1_v_reaches_the_gate
GOAL: A product owner's answer shaped as its role text and step say reaches the person's gate.
BUSINESS CONTEXT: DK-900d-1-v. A draft the role check accepts may still be refused by the store
    check that follows it, which ends the run before the person sees anything.
ARCHITECTURE: The real planning graph in a temporary git workspace with the scripted provider.
    The product owner's answer is built from the example records of the role text.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run._support import ROOT, scenario, start

pytestmark = pytest.mark.shared_layout_reader

ROLE_TEXT = ROOT / "templates" / "agents" / "product-owner.md"


def _example(ac_id: str) -> str:
    """The role text's example record of ``ac_id``."""
    text = ROLE_TEXT.read_text(encoding="utf-8")
    (block,) = [found for found in re.findall(r"^```yaml\n(.*?)^```", text, re.M | re.S)
                if re.search(rf"^id: {ac_id}$", found, re.M)]
    return block


def _first_draft(case: Any) -> dict[str, str]:
    """The L0 and one L1 example of the role text as records of the test's component."""
    files = {}
    for source, ac_id in (("BO-300", "UXP-1000"), ("BO-300a", "UXP-1000a")):
        data = yaml.safe_load(_example(source).replace("BO-300", "UXP-1000"))
        data.update(component=_answers.COMPONENT, components=["ux_prototyping"])
        files[f"{ac_id}.yaml"] = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return files


def test_a_first_draft_shaped_as_the_role_text_waits_at_the_gate_of_po(project, monkeypatch):
    # covers: DK-900d-1-v
    # angle: reachability
    from kernel.standalone_agent.families.planning import family

    scenario(project, monkeypatch, needs=_answers.NOTHING)
    monkeypatch.setitem(
        family.STAGES, "features", family.STAGES["features"]._replace(stand_in=_first_draft))
    outcome = start(project, flow=None, nodes=())
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "po"
    assert {path.rsplit("/", 1)[-1] for path in outcome.gate.paths} >= {
        "UXP-1000.yaml", "UXP-1000a.yaml"}
