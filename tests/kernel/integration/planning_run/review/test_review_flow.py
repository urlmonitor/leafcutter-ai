"""DK-900d-1 review: what cannot work is refused before a model is paid for it."""

from __future__ import annotations

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.review import _seeds
from tests.kernel.integration.planning_run.review._seeds import seeded

__all__ = ["seeded"]
pytestmark = pytest.mark.shared_layout_reader


@pytest.mark.parametrize(("flow", "nodes", "code"), [
    ("fern-and-fig/no-such-flow", (), "flow_not_found"),
    (sup.FLOW, ("detail", "nowhere"), "unknown_flow_nodes"),
])
def test_a_wrong_flow_is_refused_before_the_first_model_call(
        project, monkeypatch, flow, nodes, code):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project, flow=flow, nodes=nodes)

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == ("failed", "start_run", code)
    assert project.roles() == []


def test_more_steps_than_the_tree_limit_are_refused_naming_the_nodes(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: boundary
    project = seeded(_seeds.six_steps)
    sup.scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)

    outcome = sup.start(project, nodes=())

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "start_run", "tree_limit_exceeded")
    assert "limit of 5" in failure.remedy and "extra3" in failure.remedy
    assert project.roles() == []


def test_the_stored_children_of_the_parent_count_against_the_limit(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: seam
    """Five steps fit an empty L1; this one holds a child already."""
    project = seeded(_seeds.stored_child, _seeds.six_steps)
    sup.scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)

    outcome = sup.start(
        project, nodes=("detail", "extra0", "extra1", "extra2", "extra3"))

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "choose_stages", "tree_limit_exceeded")
    assert "UXP-920a" in failure.remedy
    assert project.roles() == ["ac-triage", "pt-classifier"]


def test_a_second_new_feature_is_refused_at_the_product_owners_check(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family

    real = family.STAGES["features"].stand_in

    def two(case):
        files = real(case)
        (name,) = [name for name in files if name.endswith("a.yaml")]
        data = yaml.safe_load(files[name])
        data["id"] = data["id"][:-1] + "b"
        files[f"{data['id']}.yaml"] = yaml.safe_dump(data, sort_keys=False)
        return files

    monkeypatch.setitem(family.STAGES, "features",
                        family.STAGES["features"]._replace(stand_in=two))
    outcome = sup.answer(project, sup.start(project))

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "check_po", "analyst_takes_one_parent")
    assert len(project.commits()) == 1
