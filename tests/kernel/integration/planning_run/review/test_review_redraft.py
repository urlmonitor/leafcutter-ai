"""DK-900d-1, second review: continuing a run whose draft failed a content check asks the
author again, once per call (W1)."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _continue(project):
    return sup.graph().continue_planning_run(sup.RUN_ID, install_root=project.install)


def test_a_draft_that_failed_its_check_is_drafted_again_once_per_call(project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family, records

    outcome = sup.start(project)
    good = family.STAGES["features"]
    monkeypatch.setitem(
        family.STAGES, "features", good._replace(stand_in=records.stand_in_features))
    outcome = sup.answer(project, outcome)
    assert outcome.status == "failed"
    findings = project.record().failure.remedy
    assert project.record().failure.node == "check_po"
    roles = project.roles()
    assert roles[-3:] == ["product-owner"] * 3, "the run itself gave the draft back twice"

    assert _continue(project).status == "failed", "the same bad draft again"
    assert project.roles() == [*roles, "product-owner"]

    monkeypatch.setitem(family.STAGES, "features", good)
    outcome = _continue(project)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "po")
    assert project.roles() == [*roles, "product-owner", "product-owner"]
    assert findings[:200] in project.calls[-1]["goal"]
    assert findings[:200] not in project.calls[len(roles) - 3]["goal"], "the first attempt"
    authored = [step for step in project.steps() if step.node_id == "author_po"]
    assert [step.requested_attempt for step in authored] == [1, 2, 3, 4, 5]
    assert len({step.id for step in authored}) == 5
    assert outcome.usage_total["calls"] == len(project.roles())
    assert project.model_steps().count("author_mockdata") == 1


def test_a_step_run_again_calls_the_provider_again_and_uses_its_answer(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    """The answer came, the step was not recorded: the specialist's own graph must not replay."""
    sup.scenario(project, monkeypatch)
    from kernel.persistence.run_store import FileRunStore
    from kernel.standalone_agent.families.planning import family

    outcome = sup.start(project)
    real = FileRunStore.append_step_run

    def die_once(store, run_id, step):
        if step.node_id == "author_po":
            monkeypatch.setattr(FileRunStore, "append_step_run", real)
            raise OSError("the step record cannot be written")
        return real(store, run_id, step)

    monkeypatch.setattr(FileRunStore, "append_step_run", die_once)
    with pytest.raises(OSError):
        sup.answer(project, outcome)
    roles = project.roles()
    good = family.STAGES["features"]
    monkeypatch.setitem(family.STAGES, "features", good._replace(stand_in=lambda case: {
        name: text.replace("title:", "title: SECOND-ANSWER", 1)
        for name, text in good.stand_in(case).items()}))

    outcome = _continue(project)

    assert project.roles() == [*roles, "product-owner"]
    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "po"), (
        project.record().failure)
    shown = (project.workspace / outcome.gate.paths[0]).parent
    assert not shown.exists(), "nothing is saved before the gate"
    drafts = [path.read_text(encoding="utf-8")
              for path in (project.workspace / outcome.gate.draft_dir).glob("*.yaml")]
    assert drafts and all("SECOND-ANSWER" in text for text in drafts)


def test_a_rule_check_that_crashes_is_repeated_without_paying_the_author(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.graphs import runtime

    outcome = sup.advance_to(project, sup.start(project), "mockdata")
    real = runtime.run_code_step

    def crash(script, arguments, **keywords):
        if "requirement_rule_check" in str(script):
            return runtime.CodeStepAnswer(1, None, "", "Traceback: it crashed")
        return real(script, arguments, **keywords)

    monkeypatch.setattr(runtime, "run_code_step", crash)
    outcome = sup.answer(project, outcome)
    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "check_po", "rule_check_unanswered")
    roles = project.roles()
    monkeypatch.setattr(runtime, "run_code_step", real)

    outcome = _continue(project)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "po"), (
        project.record().failure)
    assert project.roles() == roles
