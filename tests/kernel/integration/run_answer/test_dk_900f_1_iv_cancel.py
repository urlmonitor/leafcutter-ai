"""DK-900f-1-iv: only the person cancels a run, and only after confirming at the terminal."""

from __future__ import annotations

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import snapshot

RUN = "wf_799e0215-411"
QID = "int-0000000000000411"


@pytest.fixture
def gate(project):
    """A planning run at its business-analyst gate, with drafted records in the workspace."""
    project.seed(RUN, QID, question="Approve the business-analyst stage?",
                 choices=("approve", "cancel"), free_text=False)
    drafts = project.workspace / "docs" / "acceptance-criteria"
    drafts.mkdir(parents=True)
    (drafts / "DK-900a-1.yaml").write_text("id: DK-900a-1\n", encoding="utf-8")
    return project


def _state(project):
    run = project.run_dir(RUN)
    return (snapshot(project.workspace), (run / "run.json").read_bytes(),
            snapshot(run / "interactions"))


@pytest.mark.parametrize("session", [True, False], ids=["agent-session", "no-marker"])
def test_agent_session_cancel_is_refused_as_channel_unverified(gate, monkeypatch, session):
    # covers: DK-900f-1-iv
    # angle: discrimination
    if session:
        monkeypatch.setenv("CLAUDECODE", "1")
    before = _state(gate)

    gate.cancel(run_id=RUN).refused("channel_unverified")
    gate.cancel("atlas", RUN, proof="0" * 64).refused("channel_unverified")

    assert _state(gate) == before
    gate.assert_still_waiting(RUN, QID)
    gate.cancel("terminal", RUN).ok()


def test_cancel_through_run_command_subprocess(gate):
    # covers: DK-900f-1-iv
    # angle: reachability
    before = _state(gate)
    gate.finish(gate.popen(["cancel", RUN], session=True)).refused("channel_unverified")
    assert _state(gate) == before


def test_refused_cancel_leaves_gate_and_drafted_records_unchanged(gate):
    # covers: DK-900f-1-iv
    # angle: criterion
    """An answer's proof is no cancel proof."""
    before = _state(gate)
    proof = gate.proof("atlas", RUN, QID, {"choice_id": "approve"})
    gate.cancel("atlas", RUN, proof=proof).refused("channel_unverified")
    assert _state(gate) == before
    gate.assert_still_waiting(RUN, QID)


@pytest.mark.parametrize("word", ["n", "", "no", None, KeyboardInterrupt()],
                         ids=["n", "enter", "no", "end-of-input", "ctrl-c"])
def test_declined_confirmation_leaves_the_run_waiting_with_drafted_records_unchanged(gate, word):
    # covers: DK-900f-1-iv
    # angle: discrimination
    before = _state(gate)

    answered, person = gate.answer(RUN, ":cancel", word)

    assert answered.ok()["cancelled"] is None
    assert person.reads >= 3, "no confirmation was asked"
    assert _state(gate) == before
    assert not (gate.run_dir(RUN) / "events.jsonl").exists()
    gate.assert_still_waiting(RUN, QID)


@pytest.mark.parametrize("word", ["y", "yes"])
def test_terminal_cancel_sets_state_cancelled_and_records_channel_terminal(gate, word):
    # covers: DK-900f-1-iv
    # angle: real_artifact
    before = _state(gate)
    drafts = snapshot(gate.workspace)

    def confirm() -> str:
        assert _state(gate) == before, "written before the person confirmed"
        return word

    answered, _ = gate.answer(RUN, ":cancel", confirm)

    assert answered.ok()["cancelled"] == {"run_id": RUN, "channel": "terminal"}
    saved = gate.saved(RUN)
    assert saved["status"] == "cancelled"
    assert saved["cancel"]["channel"] == "terminal"
    assert saved["cancel"]["by"] and saved["cancel"]["at"]
    assert saved["last_status_change"]["by"] == "person"
    assert saved["last_status_change"]["channel"] == "terminal"
    assert snapshot(gate.workspace) == drafts, "a cancel throws no drafted record away"
    assert (gate.run_dir(RUN) / "interactions" / f"{QID}.json").is_file()
    assert not gate.ledger(RUN, QID).exists() and gate.resumes(RUN) == []
    assert gate.answer(None)[0].ok()["questions"] == []
    gate.submit("atlas", run_id=RUN, interaction_id=QID,
                response={"choice_id": "approve"}).refused("cancelled_or_superseded")


def test_cancel_is_recorded_only_after_the_person_confirms(gate):
    # covers: DK-900f-1-iv
    # angle: criterion
    seen: list[str] = []

    def confirm() -> str:
        seen.append(gate.saved(RUN)["status"])
        return "y"

    gate.answer(RUN, ":cancel", confirm)[0].ok()

    assert seen == ["waiting_human"], "not asked exactly once before the write"
    assert gate.saved(RUN)["status"] == "cancelled"


def test_atlas_cancel_with_its_proof_is_recorded_with_channel_atlas(gate):
    # covers: DK-900f-1-iv
    # angle: criterion
    result = gate.cancel("atlas", RUN).ok()
    assert result == {"run_id": RUN, "status": "cancelled", "channel": "atlas"}
    assert gate.saved(RUN)["cancel"]["channel"] == "atlas"


@pytest.mark.parametrize("status", [RunStatus.COMPLETED, RunStatus.FAILED])
def test_finished_run_is_not_turned_into_a_cancelled_one(project, status):
    # covers: DK-900f-1-iv
    # angle: boundary
    project.seed(status=status)
    before = (project.run_dir() / "run.json").read_bytes()
    project.cancel("terminal").refused("run_not_cancellable")
    assert (project.run_dir() / "run.json").read_bytes() == before


def test_cancel_recorded_before_channels_existed_still_loads(project):
    # covers: DK-900f-1-iv
    # angle: real_artifact
    from kernel.persistence.base import CancelInfo

    old = CancelInfo.model_validate_json('{"by": "human:user", "at": "2026-01-02T03:04:05Z"}')
    assert old.channel is None
