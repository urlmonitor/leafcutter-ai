"""DK-900b-1: what is refused before anything is paid for or written."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

OPEN = {**_answers.RECORD, "id": "UXP-920a-2", "test_spec": []}
REFUSED = {
    "default-branch": ({"branch": "main"}, "on_default_branch"),
    "not-approved": ({"changes": {"readiness": "draft"}}, "requirement_not_approved"),
    "finished": ({"changes": {"work_status": "done"}}, "requirement_finished"),
    "claimed": ({"changes": {"work_status": "in_progress"}}, "requirement_claimed"),
    "open-prerequisite": (
        {"changes": {"depends_on": ["UXP-920a-2"]}, "others": (OPEN,)}, "prerequisites_open"),
}


def _nothing_happened(project: sup.Project, before: str, record: bytes) -> None:
    assert project.calls == [], "a refused start calls no model"
    assert not [step for step in project.steps() if step.model_called]
    assert project.step_calls() == [] and project.head() == before
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record, "nothing claimed"
    assert not (project.workspace / _answers.TEST_PATH).exists()


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_a_start_the_fast_lane_would_not_make_is_refused_before_any_cost(
        install, tmp_path, monkeypatch, case):
    # covers: DK-900b-1
    # angle: failure
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    workspace, code = REFUSED[case]
    project = sup.make_project(install, tmp_path, **workspace)
    sup.scenario(project, monkeypatch)
    before, record = project.head(), (project.workspace / _answers.RECORD_PATH).read_bytes()

    outcome = sup.start(project)

    assert (outcome.status, outcome.gate) == ("failed", None)
    assert project.record().failure.code == code
    _nothing_happened(project, before, record)


def test_a_start_with_a_role_that_cannot_run_alone_stops_before_the_first_model_call(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    """pr-reviewer and test-breaker have no standalone runner yet (runner.SUPPORTED_ROLES)."""
    sup.scenario(project, monkeypatch, declare_roles=False)
    before, record = project.head(), (project.workspace / _answers.RECORD_PATH).read_bytes()

    outcome = sup.start(project)

    failure = project.record().failure
    assert (outcome.status, failure.code) == ("failed", "role_unavailable")
    for role in _answers.NOT_STANDALONE:
        assert role in failure.remedy
    _nothing_happened(project, before, record)


def test_the_route_request_names_exactly_one_requirement():
    # covers: DK-900b-1
    # angle: boundary
    request = sup.graph().BuildRequest

    assert request(_answers.AC_ID).ac_id == _answers.AC_ID
    for subjects in ((), (_answers.AC_ID, "UXP-920a-2"), ("",)):
        with pytest.raises(ValueError):
            request(*subjects)
    with pytest.raises(TypeError):
        request(_answers.AC_ID, unknown="field")
