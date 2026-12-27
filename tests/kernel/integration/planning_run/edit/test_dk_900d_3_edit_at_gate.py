"""DK-900d-3: "edit" at the business-analyst gate runs the analyst again, fresh from the run's
recorded state plus the person's feedback, and the run waits at the same gate again."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.edit import _analyst
from tests.kernel.integration.planning_run.edit import _support as edits
from tests.kernel.integration.planning_run.edit._analyst import (
    FEEDBACK,
    FIRST_MARK,
    REVISED_MARK,
)

pytestmark = pytest.mark.shared_layout_reader

COUNTS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens", "calls")


def test_planning_graph_is_driven_through_its_public_entry_with_the_scripted_provider(waiting):
    # covers: DK-900d-3
    # angle: reachability
    """`leafcutter status` shows the choice, `leafcutter answer` takes and records it, and the
    run goes on by itself in its own process."""
    assert "edit" in edits.offered(waiting), sorted(edits.offered(waiting))

    person = waiting.type_at_terminal(f"edit -- {FEEDBACK}")

    assert "[edit]" in person.shown
    entry = waiting.entry()
    assert entry["channel"] == "terminal"
    assert entry["submission"]["response"] == edits.EDIT
    assert waiting.settled() == "waiting_human", waiting.record().failure
    (goal,) = edits.analyst_goals(waiting)
    assert FEEDBACK in goal


def test_edit_runs_the_ba_again_as_a_new_step_with_its_own_usage_record(waiting):
    # covers: DK-900d-3
    # angle: criterion
    steps_before = waiting.node_ids()

    edits.edit(waiting)

    first, second = edits.analyst_steps(waiting)
    assert first.id != second.id and first.attempt != second.attempt
    assert (second.node_kind, second.model_called, second.outcome) == ("model", True, "completed")
    assert [used.input_tokens for used in second.usage] == [30000]
    assert [call["assignment"]["role"] for call in waiting.worker_calls()] == ["business-analyst"]
    assert len(edits.analyst_goals(waiting)) == 1, "one provider call, no earlier step re-run"
    assert waiting.node_ids()[:len(steps_before)] == steps_before
    assert waiting.project.store().list_run_dirs() == [waiting.run_id]


def test_edit_context_is_built_only_from_recorded_state_and_feedback(waiting):
    # covers: DK-900d-3
    # angle: criterion
    drafted = sorted(edits.drafts(waiting))
    (first,) = edits.analyst_steps(waiting)
    first_folder = (first.output or {})["output_dir"]

    edits.edit(waiting)

    second = edits.analyst_steps(waiting)[-1]
    (goal,) = edits.analyst_goals(waiting)
    keys = list(second.state_keys_read)
    assert edits.sections(goal) == keys, "every part of the context is a named state key"
    assert set(first.state_keys_read) < set(keys), "the stage's inputs, and more"
    assert {"request", "classification", "saved_artifacts"} <= set(keys)
    assert _answers.REQUEST in goal and FEEDBACK in goal
    missing = [ac_id for ac_id in drafted if f"{FIRST_MARK}_{ac_id}" not in goal]
    assert len(drafted) == 25 and not missing, f"drafted records not sent: {missing}"
    assert goal.count("## request\n") == 1, "the first step's context was carried in"
    for carried in (first.id, first_folder, json.dumps(first_folder)[1:-1], _answers.TRIAGE_MARK):
        assert carried not in goal, carried


def test_edit_context_stays_within_the_allowance_and_over_allowance_stops_before_the_model_call(
        waiting):
    # covers: DK-900d-3
    # angle: criterion
    """The allowance is shrunk after the first draft, so only the edit step meets it."""
    assert "edit" in edits.offered(waiting), sorted(edits.offered(waiting))
    waiting.project.allow(author_ba=1)

    status = edits.answer_now(waiting, edits.EDIT)

    record = waiting.record()
    assert (status, record.failure and record.failure.node) == ("failed", "author_ba")
    assert (record.failure.kind, record.failure.restartable) == ("limit_exceeded", True)
    assert record.failure.allowance_tokens == 1 and record.failure.measured_tokens > 1
    assert edits.analyst_goals(waiting) == [], "the model was called"
    assert [len(step.usage) for step in edits.analyst_steps(waiting) if step.usage] == [1]

    waiting.project.allow()
    outcome = sup.graph().continue_planning_run(
        waiting.run_id, install_root=waiting.project.install)

    assert (outcome.status, outcome.gate and outcome.gate.stage) == ("waiting_human", "ba")
    assert FEEDBACK in waiting.project.calls[-1]["goal"], "the feedback was lost by the stop"


def test_run_waits_at_the_same_ba_gate_with_the_revised_draft(waiting):
    # covers: DK-900d-3
    # angle: criterion
    head = waiting.project.head()
    old_question = edits.pending(waiting)["interaction_id"]

    edits.edit(waiting)

    state = edits.state(waiting)
    asked = edits.pending(waiting)
    assert state["paused_at_gate"] == "gate_ba"
    assert asked["interaction_id"] != old_question, "an answered question cannot be answered again"
    revised = edits.drafts(waiting)
    parent = min(revised).rsplit("-", 1)[0]
    assert sorted(revised) == sorted(_analyst.ids(parent, revised=True)), "the dropped one stays out"
    for ac_id, path in revised.items():
        assert path in asked["text"]
        assert f"{REVISED_MARK}_{ac_id}" in state["files"][path]
    assert f"{parent}-5-iv" not in asked["text"] and f"{parent}-5-iv" not in state["ac_ids"]
    assert waiting.project.head() == head and waiting.project.store_changes() == ""
    assert {"approve", "cancel"} <= edits.offered(waiting)


def test_first_ba_usage_record_is_kept_and_the_run_total_counts_both_steps(waiting):
    # covers: DK-900d-3
    # angle: criterion
    from kernel.graphs.runtime import run_usage
    from kernel.observability.run_usage import breakdown

    record = waiting.run_dir() / "author_ba" / "attempt-1" / "result.json"
    before = record.read_bytes()
    total_before = run_usage(waiting.project.store(), waiting.run_id)
    assert [used.input_tokens for used in edits.analyst_steps(waiting)[0].usage] == [50000]

    edits.edit(waiting)

    assert record.read_bytes() == before
    total = run_usage(waiting.project.store(), waiting.run_id)
    second = {"input_tokens": 30000, "output_tokens": 1000, "cache_write_tokens": 400,
              "cache_read_tokens": 600, "calls": 1}
    assert {name: total[name] for name in COUNTS} == {
        name: total_before[name] + second[name] for name in COUNTS}
    rows = breakdown(waiting.project.store(), waiting.run_id)["steps"]
    figures = [row["total_tokens"] for row in rows if row["node_id"] == "author_ba"]
    assert figures == [52000, 31000]


def test_after_edit_and_approve_the_next_step_works_from_the_revised_draft(waiting):
    # covers: DK-900d-3
    # angle: seam
    edits.edit(waiting)
    revised = edits.drafts(waiting)

    status = edits.answer_now(waiting, {"choice_id": "approve"})

    assert (status, edits.state(waiting)["paused_at_gate"]) == ("waiting_human", "gate_itpo"), (
        waiting.record().failure)
    handed = waiting.worker_calls()[-1]["assignment"]
    assert handed["role"] == "it-po"
    assert sorted(item["id"] for item in handed["handoff"]["records"]) == sorted(revised)
    committed = waiting.project.commits()[-1]["paths"]
    assert set(revised.values()) <= set(committed)
    dropped = f"{min(revised).rsplit('-', 1)[0]}-5-iv"
    assert dropped not in waiting.project.records()
    for ac_id in revised:
        assert waiting.project.stored(ac_id)["title"] == f"{REVISED_MARK}_{ac_id}"


def test_used_up_edit_budget_keeps_the_gate_open_with_approve_redraft_and_cancel(waiting):
    # covers: DK-900d-3
    # angle: boundary
    """One edit per gate, the limit the JavaScript route has today (MAX_EDIT_RETRIES = 1)."""
    edits.edit(waiting)

    assert edits.offered(waiting) == {"approve", "redraft", "cancel"}
    refused_code, refused = waiting.submit(
        edits.EDIT, interaction_id=edits.pending(waiting)["interaction_id"])
    assert refused_code != 0 and refused["reason"]["code"] != "usage", refused
    assert waiting.record().status.value == "waiting_human"
    assert len(edits.analyst_steps(waiting)) == 2

    status = edits.answer_now(
        waiting, {"choice_id": "redraft", "free_text": "Split the resume scenario."})

    assert status == "waiting_human", waiting.record().failure
    assert edits.state(waiting)["paused_at_gate"] == "gate_ba"
    assert len(edits.analyst_steps(waiting)) == 3
    assert "Split the resume scenario." in edits.analyst_goals(waiting)[-1]
    assert edits.offered(waiting) == {"approve", "redraft", "cancel"}


@pytest.mark.parametrize(("action", "end"), [("approve", "waiting_human"), ("cancel", "cancelled")])
def test_run_waiting_with_the_earlier_two_choice_question_is_still_answered(waiting, action, end):
    # covers: DK-900d-3
    # angle: seam
    """Passes before the change and must keep passing: the stored question offers no edit."""
    path = waiting.run_dir() / "interactions" / f"{waiting.interaction_id}.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["packet"]["choices"] = [
        c for c in body["packet"]["choices"] if c["id"] in ("approve", "cancel")]
    body["packet"]["free_text_allowed"] = False
    path.write_text(json.dumps(body), encoding="utf-8")

    waiting.accepted({"choice_id": action})

    assert waiting.settled() == end, waiting.record().failure
