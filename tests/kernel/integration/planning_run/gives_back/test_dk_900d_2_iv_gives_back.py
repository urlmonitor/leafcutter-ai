"""DK-900d-2-iv: a planning run gives a refused draft back to its author, at most twice a stage.

Every run here goes through the real start and drive with the scripted stand-in provider.
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from typing import Any, cast

import pytest
import yaml

from kernel.standalone_agent.ba import claude_host
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _race
from tests.kernel.integration.planning_run.asked_again import _stub as stub
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_other_gates import (
    FEEDBACK, _at_gate, _hand_back,
)
from unit_tests.standalone_agent.planning_roles import _planning_checks as checks

pytestmark = pytest.mark.shared_layout_reader

AUTHORS = {"mockdata": "mock-data-author", "po": "product-owner", "ba": "business-analyst",
           "itpo": "it-po", "test_design": "test-designer"}


def _refuse(monkeypatch: Any, times: int, stage: str = "po", code: str = "rule_check_failed",
            before: Any = None) -> list[str]:
    """Let the check of ``stage`` refuse its next drafts; returns the findings as they fall."""
    from kernel.graphs.planning.checks import step
    from kernel.graphs.planning.request import StageStop

    real = step._trial
    said: list[str] = []

    def trial(env: Any, checked: str, *rest: Any) -> Any:
        if checked != stage or len(said) >= times:
            return real(env, checked, *rest)
        said.append(f"FINDING-{len(said) + 1}")
        if before:
            before(env)
        raise StageStop(f"check_{stage}", kind="check_failed", code=code, remedy=said[-1])

    monkeypatch.setattr(step, "_trial", trial)
    return said


def _asked(project: Any, stage: str = "po") -> list[str]:
    """What the author of the stage was sent, per call."""
    return [call["goal"] for call in project.calls if call["role"] == AUTHORS[stage]]


def _continue(project: Any) -> Any:
    return sup.graph().continue_planning_run(sup.RUN_ID, install_root=project.install)


def test_the_real_rule_check_gives_a_bad_draft_back_and_the_run_reaches_its_gate(
        project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: reachability
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family, records

    good, answers = family.STAGES["features"], []

    def first_bad(case: Any) -> Any:
        answers.append(case)
        return (records.stand_in_features if len(answers) == 1 else good.stand_in)(case)

    monkeypatch.setitem(family.STAGES, "features", good._replace(stand_in=first_bad))

    outcome = sup.answer(project, sup.start(project))

    assert (outcome.status, outcome.gate and outcome.gate.stage) == ("waiting_human", "po"), (
        project.record().failure)
    assert project.record().failure is None
    first, second = _asked(project)
    assert "check_findings" not in first
    assert "## check_findings" in second and "priority" in second.split("## check_findings")[1]
    refused = [s for s in project.steps() if (s.node_id, s.outcome) == ("check_po", "failed")]
    assert len(refused) == 1 and "priority" in refused[0].output["findings"]


@pytest.mark.parametrize("stage", list(AUTHORS))
def test_every_author_stage_gets_its_findings_back(stage, project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: criterion
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 1, stage)

    outcome = sup.advance_to(project, sup.start(project), stage)

    asked = _asked(project, stage)
    assert outcome.status == "waiting_human" and len(asked) == 2
    assert "## check_findings\nFINDING-1" in asked[1]


def test_the_run_stops_after_two_times_and_resume_asks_once_more(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 4)

    outcome = sup.answer(project, sup.start(project))

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "check_po", "rule_check_failed")
    assert failure.restartable and failure.remedy == "FINDING-3"
    assert [("FINDING-1" in goal, "FINDING-2" in goal) for goal in _asked(project)] == [
        (False, False), (True, False), (False, True)]

    assert _continue(project).status == "failed", "the fourth draft is refused too"
    assert len(_asked(project)) == 4 and "FINDING-3" in _asked(project)[-1]
    assert _continue(project).gate.stage == "po"
    authored = [s.requested_attempt for s in project.steps() if s.node_id == "author_po"]
    assert authored == [1, 2, 3, 4, 5]


def test_every_refused_attempt_is_recorded_with_its_findings(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 3)

    sup.answer(project, sup.start(project))

    refused = [s for s in project.steps() if (s.node_id, s.outcome) == ("check_po", "failed")]
    assert [s.output for s in refused] == [
        {"code": "rule_check_failed", "findings": f"FINDING-{n}", "author_attempt": n}
        for n in (1, 2, 3)]


def test_the_count_is_kept_per_stage(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 2, "po")
    outcome = sup.advance_to(project, sup.start(project), "po")
    _refuse(monkeypatch, 2, "ba")

    outcome = sup.answer(project, outcome)

    assert (outcome.status, outcome.gate and outcome.gate.stage) == ("waiting_human", "ba")
    assert (len(_asked(project, "po")), len(_asked(project, "ba"))) == (3, 3)


def test_the_count_survives_a_process_that_dies(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: failure
    """The process dies while the author is asked again; the next one counts on, not anew."""
    sup.scenario(project, monkeypatch)
    from kernel.graphs import runtime

    _refuse(monkeypatch, 9)
    real = runtime.run_model_step_once

    def die(step: Any, *args: Any, **keywords: Any) -> Any:
        if step.step_id == "author_po" and keywords.get("attempt") == 2:
            monkeypatch.setattr(runtime, "run_model_step_once", real)
            raise KeyboardInterrupt
        return real(step, *args, **keywords)

    first = sup.start(project)
    monkeypatch.setattr(runtime, "run_model_step_once", die)
    with pytest.raises(KeyboardInterrupt):
        sup.answer(project, first)

    assert _continue(project).status == "failed"
    assert len(_asked(project)) == 3, "one call before and two after: two give-backs in all"


def test_a_persons_text_and_the_handed_back_draft_reach_every_attempt(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: discrimination
    first = _at_gate(project, monkeypatch, "po")
    _refuse(monkeypatch, 2)

    again = _hand_back(project, first, "edit")

    assert (again.status, again.gate and again.gate.stage) == ("waiting_human", "po")
    revised = _asked(project)[1:]
    assert len(revised) == 3
    for number, goal in enumerate(revised):
        assert f"## feedback\n{FEEDBACK}" in goal, f"lost at attempt {number + 2}"
        assert "UXP-1000" in goal.split("## proposals\n")[1]


@pytest.mark.parametrize("code", ["rule_check_unanswered", "tree_limit_check_failed"])
def test_a_check_that_could_not_answer_costs_no_author_call(project, monkeypatch, code):
    # covers: DK-900d-2-iv
    # angle: discrimination
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 1, code=code)

    outcome = sup.answer(project, sup.start(project))

    assert (outcome.status, project.record().failure.code) == ("failed", code)
    assert len(_asked(project)) == 1


def test_a_cancelled_run_asks_no_author_again(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: failure
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 1, before=lambda env: _race.write_cancel(env.store, env.run_id))

    outcome = sup.answer(project, sup.start(project))

    assert outcome.status == "cancelled" and len(_asked(project)) == 1


def _yaml_files(stage: str, sent: dict[str, Any]) -> dict[str, str]:
    """A valid answer of the stage's author, who writes the YAML of its records itself."""
    from kernel.standalone_agent.families.planning import family

    if stage == "po":
        return {"UXP-1000.yaml": yaml.safe_dump(stub.record("UXP-1000", "L0"), sort_keys=False)}
    records = {record["id"]: record for record in sent["records"]}
    return family.STAGES["enrich"].stand_in(
        cast(Any, SimpleNamespace(facts={"records": records})))


@pytest.mark.parametrize(
    "stage", [stage for stage in ("po", "itpo") if AUTHORS[stage] in checks.yaml_roles()])
def test_an_it_po_with_unreadable_yaml_is_told_the_place_in_the_same_run(
        project, monkeypatch, stage):
    # covers: DK-900d-2-iv
    # angle: reachability
    """gr-plan-15436938 with a stubbed claude: only the exception was named. The it-po is asked
    as long as it writes YAML itself, the product owner in any case."""
    calls: list[dict[str, Any]] = []
    line = "notes: the level is named: L9"

    def run(argv: Any, **kwargs: Any) -> Any:
        calls.append(json.loads(kwargs["input"]))
        assert len(calls) < 5, "the step is asked again and again"
        files = _yaml_files(stage, calls[-1])
        if len(calls) == 1:
            files[next(iter(files))] += f"{line}\n"
        reply = stub.reply({"files": list(files), "anomalies": []}, files)
        return subprocess.CompletedProcess(argv, 0, json.dumps(stub.envelope(reply, 1)), "")

    sup.scenario(project, monkeypatch)
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {f"author_{stage}": {"provider": "claude", "model_tier": "smart"}},
    }), encoding="utf-8")

    outcome = sup.advance_to(project, sup.start(project), stage)

    assert (outcome.status, len(calls)) == ("waiting_human", 2)
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert f"column {line.index(': L9') + 1}," in told and "mapping values are not allowed here" in told
