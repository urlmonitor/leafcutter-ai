"""DK-900f-5 / DK-900b-1-ii: a workspace that cannot take an answer, and what cancel leaves."""

from __future__ import annotations

from pathlib import Path

import pytest

from kernel.contracts.enums import RunStatus
from kernel.persistence.base import CancelInfo
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader

NOTE = "note.txt"


class Killed(BaseException):
    """The process dies here: no handler of the kernel sees it."""


def _record_file(run: ans.Waiting) -> Path:
    return run.project.workspace / _answers.RECORD_PATH


def _refused(run: ans.Waiting, choice: str, *words: str) -> str:
    """Submit an answer that must be refused with nothing recorded; return the refusal."""
    steps = run.node_ids()
    code, answer = run.submit({"choice_id": choice})
    assert code == 2 and answer["reason"]["code"] == "answer_refused", answer
    text = answer["reason"]["text"]
    assert text.startswith("Nothing was recorded: "), text
    assert all(word in text for word in words), text
    run.assert_nothing_recorded(steps)
    return text


def test_another_branch_is_refused_until_the_person_switches_back(waiting):
    # covers: DK-900f-5-iii
    # angle: failure
    run = waiting(ans.RED)
    workspace = run.project.workspace
    sup.git(workspace, "checkout", "-q", "-b", "elsewhere")

    for choice in ("redraft", "cancel"):
        _refused(run, choice, "elsewhere", f"git switch {_answers.BRANCH}", "answer again")

    sup.git(workspace, "checkout", "-q", _answers.BRANCH)
    assert not run.accepted({"choice_id": "cancel"})["replayed"]
    assert run.settled() == "cancelled", run.record().failure


def test_a_commit_of_the_person_is_refused_with_a_way_back_that_loses_nothing(waiting):
    # covers: DK-900f-5-iii
    # angle: failure
    run = waiting(ans.RED)
    workspace = run.project.workspace
    left_at = sup.git(workspace, "rev-parse", "HEAD").strip()
    (workspace / NOTE).write_text("mine\n", encoding="utf-8")
    sup.git(workspace, "add", NOTE)
    sup.git(workspace, "commit", "-q", "-m", "a note of the person")

    for choice in ("redraft", "cancel"):
        _refused(run, choice, f"git reset --mixed {left_at}", "git branch", "answer again")

    sup.git(workspace, "branch", "kept-work")
    sup.git(workspace, "reset", "-q", "--mixed", left_at)
    text = _refused(run, "redraft", NOTE, "do not commit")
    assert "commit, stash" not in text
    (workspace / NOTE).unlink()
    run.accepted({"choice_id": "cancel"})
    assert run.settled() == "cancelled", run.record().failure
    assert sup.git(workspace, "show", f"kept-work:{NOTE}").strip() == "mine"


def test_a_foreign_file_refuses_retry_and_redraft_and_leaves_the_answer_free(waiting):
    # covers: DK-900f-5-iii
    # angle: failure
    run = waiting(ans.RED)
    note = run.project.workspace / NOTE
    note.write_text("mine\n", encoding="utf-8")

    for choice in ("retry", "redraft"):
        _refused(run, choice, f"git stash push -u -- {NOTE}`", "do not commit")

    note.unlink()
    assert not run.accepted({"choice_id": "redraft"})["replayed"]
    assert run.settled() == "waiting_host", run.record().failure
    run.assert_delivered_once()


def _follow_stash(run: ans.Waiting, text: str) -> None:
    """Run the stash command exactly as the refusal names it."""
    command = text.split("`git stash ", 1)[1].split("`", 1)[0]
    sup.git(run.project.workspace, "stash", *command.split())


def test_the_named_stash_sets_a_changed_tracked_file_aside_and_the_answer_goes_on(waiting):
    # covers: DK-900f-5-iii
    # angle: criterion
    run = waiting(ans.RED)
    source = run.project.workspace / _answers.SOURCE_PATH
    source.write_text("# mine\n", encoding="utf-8")

    _follow_stash(run, _refused(run, "redraft", _answers.SOURCE_PATH))

    run.accepted({"choice_id": "redraft"})
    assert run.settled() == "waiting_host", run.record().failure
    assert "# mine" in sup.git(run.project.workspace, "stash", "show", "-p")


@pytest.mark.parametrize("stage, path", [
    (ans.RED, _answers.TEST_PATH), (ans.GREEN, _answers.SOURCE_PATH)])
def test_a_changed_file_of_the_run_leads_out_by_cancel_and_stays(stage, path, waiting):
    # covers: DK-900f-5-iii
    # angle: failure
    run = waiting(stage)
    workspace = run.project.workspace
    changed = workspace / path
    changed.write_text("# the person's version\n", encoding="utf-8")
    words = (path, "Keep your copy", "`cancel`", "`git stash pop` first")

    for choice in ("retry", "redraft"):
        _refused(run, choice, *words)
    sup.git(workspace, "stash", "push", "-q", "-u", "--", path)  # what a person may try
    _refused(run, "redraft", *words)
    sup.git(workspace, "stash", "pop", "-q")
    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert changed.read_text(encoding="utf-8") == "# the person's version\n"
    assert run.project.requirement()["work_status"] == "todo"
    assert path in run.record().end_reason.text


def test_cancel_says_that_the_staged_copy_of_the_record_still_holds_the_claim(waiting):
    # covers: DK-900b-1-ii
    # angle: failure
    run = waiting(ans.RED)
    record = _record_file(run)
    record.write_bytes(record.read_bytes() + b"# staged by the person\n")
    sup.git(run.project.workspace, "add", _answers.RECORD_PATH)

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert run.project.requirement()["work_status"] == "todo"
    staged = sup.git(run.project.workspace, "show", f":{_answers.RECORD_PATH}")
    assert "work_status: in_progress" in staged and "# staged by the person" in staged
    held = run.record().end_reason
    assert held.code == "claim_not_released", held
    assert "git index" in held.text and _answers.RECORD_PATH in held.text, held.text


def test_cancel_after_the_record_was_removed_does_not_ask_to_edit_it(waiting):
    # covers: DK-900b-1-ii
    # angle: boundary
    run = waiting(ans.RED)
    _record_file(run).unlink()

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert not _record_file(run).exists()
    held = run.record().end_reason
    assert held.code == "cancel_left_files", held
    assert "Removed by someone else" in held.text and "set work_status" not in held.text
    sup.git(run.project.workspace, "checkout", "HEAD", "--", _answers.RECORD_PATH)
    assert run.project.requirement()["work_status"] == "todo"


def test_cancel_with_a_foreign_file_keeps_the_file_and_releases_the_claim(waiting):
    # covers: DK-900b-1-ii
    # angle: discrimination
    run = waiting(ans.RED)
    note = run.project.workspace / NOTE
    note.write_text("mine\n", encoding="utf-8")

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert note.read_text(encoding="utf-8") == "mine\n"
    run.assert_cancelled_and_taken_back()
    assert run.record().end_reason is None


def test_cancel_releases_the_claim_and_keeps_the_persons_edit_of_the_record(waiting):
    # covers: DK-900b-1-ii
    # angle: failure
    run = waiting(ans.RED)
    record = _record_file(run)
    record.write_bytes(record.read_bytes() + b"# the person corrected a criterion\n")

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert run.project.requirement()["work_status"] == "todo"
    assert b"# the person corrected a criterion" in record.read_bytes()
    assert not (run.project.workspace / _answers.TEST_PATH).exists()
    held = run.record().end_reason
    assert held.code == "cancel_left_files", held
    assert _answers.RECORD_PATH in held.text and "claim is released" in held.text, held.text
    assert held.text in run.record().last_status_change.why


def test_cancel_says_so_when_the_claim_cannot_be_released(waiting):
    # covers: DK-900b-1-ii
    # angle: failure
    """Two claim lines: which one counts cannot be told, so the file is left as it is."""
    run = waiting(ans.RED)
    record = _record_file(run)
    edited = record.read_bytes() + b"work_status: in_progress\n"
    record.write_bytes(edited)

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert record.read_bytes() == edited
    held = run.record().end_reason
    assert held.code == "claim_not_released", held
    assert "claim was NOT released" in held.text and _answers.RECORD_PATH in held.text
    assert held.text in run.record().last_status_change.why


def test_a_run_still_driven_refuses_the_answer_and_says_to_try_again(waiting):
    # covers: DK-900f-5-v
    # angle: boundary
    run = waiting(ans.RED)
    with file_lock(run.run_dir() / "drive.lock"):
        _refused(run, "redraft", "another process", "Try again")


def test_an_unreadable_checkpoint_is_a_refusal(waiting):
    # covers: DK-900f-5-iv
    # angle: failure
    run = waiting(ans.RED)
    (run.run_dir() / "checkpoints.sqlite").write_bytes(b"not a database, " * 64)

    _refused(run, "redraft", "checkpoint", "cannot be read")


def test_a_cancel_recorded_before_the_answer_is_carried_out_stops_it(waiting):
    # covers: DK-900f-1-iv
    # angle: failure
    run = waiting(ans.RED)
    run.accepted({"choice_id": "redraft"}, worker=ans.DEAD_WORKER)
    from kernel.graphs.build_run.answer import apply
    from kernel.graphs.build_run.drive import run_env

    store, record = run.project.store(), run.record()
    cancel = CancelInfo(by="human:someone", at=record.updated_at, channel="terminal")
    store.update_run(record.model_copy(update={"cancel": cancel, "status": RunStatus.CANCELLED}))
    steps = run.node_ids()

    apply(run_env(run.project.install, run.run_id), {"choice_id": "redraft"})

    assert run.record().status.value == "cancelled"
    assert run.node_ids() == steps and run.project.calls == []


def test_continue_asks_a_half_asked_question_to_its_end(waiting):
    # covers: DK-900f-5-v
    # angle: boundary
    """Died between "the run waits" and the checkpoint; nobody answered the question."""
    from kernel.graphs import runtime, worker

    run = waiting(ans.RED)
    run.accepted({"choice_id": "retry"}, worker=ans.DEAD_WORKER)
    real = runtime.record_step

    def die(*args, **kwargs):
        if args[2] == "open_gate_red_gate":
            raise Killed
        return real(*args, **kwargs)

    with run.monkeypatch.context() as patch:
        patch.setattr(runtime, "record_step", die)
        with pytest.raises(Killed):
            worker.main([run.run_id, "--resume", run.interaction_id],
                        install_root=run.project.install)
    asked = run.question()

    outcome = run.carry_on()

    assert outcome.status == "waiting_human", run.record().failure
    assert outcome.gate.interaction_id == asked == run.question()
    assert run.project.calls == []
    run.assert_nothing_delivered()
