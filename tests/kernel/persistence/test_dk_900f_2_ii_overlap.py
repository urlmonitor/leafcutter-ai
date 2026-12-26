"""
MODULE: tests.kernel.persistence.test_dk_900f_2_ii_overlap
GOAL: Red-first tests of DK-900f-2-ii: two writers that change one run's record at the same
    moment both find their change in it, or one is refused and leaves nothing.
BUSINESS CONTEXT: A lost cancel or a lost workspace makes the run list wrong for everyone.
ARCHITECTURE: Two-process cases use the file gate of overlap_child: both processes have read
    the same record before either writes, and the test chooses who writes last. The other cases
    interfere in process by wrapping FileRunStore.compare_and_update.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kernel.contracts.base import utc_now
from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.persistence.base import CancelInfo, RunRecord, StatusChange
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.persistence import overlap_child as overlap
from tests.kernel.run_list_support import make_install, set_maker_answer, write_run

RUN = sup.RUN
INTERFERENCE_LIMIT = 50
# The keys of run.json of a waiting planning run as written before this change.
KEYS_BEFORE = frozenset({
    "run_id", "root_task_id", "status", "state_revision", "trace", "cancel", "registry_hash",
    "created_at", "updated_at"})


@pytest.fixture
def project(tmp_path, monkeypatch, capsys):
    """One install with a fake workspace maker and planning run gr-plan-0203 at its gate."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install, log_root = make_install(tmp_path)
    set_maker_answer(install / "scripts", [])
    made = sup.Project(install, log_root, tmp_path, monkeypatch, capsys)
    made.seed(question="Approve the business-analyst stage?",
              choices=("approve", "cancel"), free_text=False)
    return made


def _status(project: sup.Project) -> dict[str, Any]:
    return project.call("status", RUN).ok()


def _branches(status: dict[str, Any]) -> list[str]:
    """The branches the status names, sorted: list order follows finishing order."""
    return sorted(workspace["branch"] for workspace in status["workspaces"])


def _writer(project: sup.Project, gate: Path, label: str):
    """Start the process of one change: "cancel" or the slug of a workspace to add."""
    if label != "cancel":
        return overlap.spawn(gate, label, RUN, "workspace", str(project.log_root), label)
    proof = project.proof("terminal", RUN, "cancel", {})
    return overlap.spawn(gate, label, RUN, "cancel", str(project.install),
                         str(project.config_dir), proof)


def _both_at_once(project: sup.Project, order: tuple[str, str]) -> None:
    """Make both changes from two processes that read the same record; both must succeed."""
    gate = project.base / "gate"
    gate.mkdir()
    processes = {label: _writer(project, gate, label) for label in order}
    ended = overlap.write_in_order(gate, processes, order)
    for label, (code, out, err) in ended.items():
        assert code == 0, f"{label} exited {code}: {out} {err}"


def _assert_cancelled_with_workspace(project: sup.Project) -> None:
    status = _status(project)
    assert status["status"] == "cancelled"
    assert _branches(status) == ["ac/run-a"]
    change = status["last_status_change"]
    assert (change["by"], change["channel"]) == ("person", "terminal")
    cancel = project.saved()["cancel"]
    assert cancel is not None, "the cancel is not in run.json"
    assert cancel["by"].startswith("human:")
    assert cancel["channel"] == "terminal"


def test_two_processes_each_add_a_workspace_and_both_are_named_once(project):
    # covers: DK-900f-2-ii
    # angle: discrimination
    _both_at_once(project, ("run-a", "run-b"))

    assert _branches(_status(project)) == ["ac/run-a", "ac/run-b"]


def test_run_json_written_with_number_zero_is_changed_without_a_new_field(tmp_path):
    # covers: DK-900f-2-ii
    # angle: real_artifact
    _, log_root = make_install(tmp_path)
    store = write_run(log_root, RUN, RunStatus.WAITING_HUMAN)
    path = store.run_dir(RUN) / "run.json"
    before = json.loads(path.read_text(encoding="utf-8"))
    assert before["state_revision"] == 0
    assert KEYS_BEFORE <= set(before)

    runtime.record_workspace(store, RUN, overlap.maker_answer("run-a", tmp_path))

    after = json.loads(path.read_text(encoding="utf-8"))
    assert [w["branch"] for w in after["workspaces"]] == ["ac/run-a"]
    assert set(after) == set(before) | {"workspaces"}
    assert after["state_revision"] == 1, "an accepted change did not raise the number"


def test_terminal_cancel_command_and_a_new_workspace_at_once_are_both_in_the_status(project):
    # covers: DK-900f-2-ii
    # angle: reachability
    _both_at_once(project, ("run-a", "cancel"))

    _assert_cancelled_with_workspace(project)


@pytest.mark.parametrize(
    "order",
    [("run-a", "run-b"), ("run-b", "run-a"), ("cancel", "run-a"), ("run-a", "cancel")],
    ids=["a-then-b", "b-then-a", "cancel-then-workspace", "workspace-then-cancel"])
def test_either_finishing_order_keeps_both_changes(project, order):
    # covers: DK-900f-2-ii
    # angle: discrimination
    _both_at_once(project, order)

    if "cancel" in order:
        _assert_cancelled_with_workspace(project)
    else:
        assert _branches(_status(project)) == ["ac/run-a", "ac/run-b"]


def test_adopting_a_run_that_is_cancelled_meanwhile_keeps_the_person_and_channel(
        tmp_path, monkeypatch):
    # covers: DK-900f-2-ii
    # angle: discrimination
    _, log_root = make_install(tmp_path)
    store = write_run(log_root, RUN, RunStatus.WAITING_HUMAN)
    seeded = store.get_run(RUN)
    assert (seeded.name, seeded.run_kind, seeded.branch, seeded.last_status_change) == (
        None, None, None, None)
    at = utc_now()
    cancel = CancelInfo(by="human:u", at=at, channel="terminal")
    change = StatusChange(by="person", channel="terminal", at=at, why="the person cancelled")
    real = FileRunStore.compare_and_update
    others: list[bool] = []

    def cancelled_first(self: FileRunStore, record: RunRecord, expected: int) -> bool:
        if not others:
            current = self.get_run(RUN)
            others.append(real(self, current.model_copy(update={
                "status": RunStatus.CANCELLED, "cancel": cancel, "name": "the other name",
                "last_status_change": change}), current.state_revision))
        return real(self, record, expected)

    monkeypatch.setattr(FileRunStore, "compare_and_update", cancelled_first)

    runtime.open_run(store, RUN, run_kind="planning", name="the adopting name",
                     branch="ac/run-a")

    assert others == [True], "the other writer's change was not made"
    record = store.get_run(RUN)
    assert record.cancel == cancel
    assert record.status is RunStatus.CANCELLED
    assert record.last_status_change == change
    assert record.name == "the other name"
    assert (record.run_kind, record.branch) == ("planning", "ac/run-a")


def _keep_changing(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Let another real write of the record be accepted before every attempt of the writer.

    The other writer passes the number it read, as the graph writers do.
    """
    real = FileRunStore.compare_and_update
    others: list[bool] = []

    def overtaken(self: FileRunStore, record: RunRecord, expected: int) -> bool:
        if len(others) < INTERFERENCE_LIMIT:
            current = self.get_run(record.run_id)
            others.append(real(self, current.model_copy(update={"updated_at": utc_now()}),
                               current.state_revision))
        return real(self, record, expected)

    monkeypatch.setattr(FileRunStore, "compare_and_update", overtaken)
    return others


def _add_workspace(project: sup.Project) -> None:
    runtime.record_workspace(project.store(), RUN, overlap.maker_answer("run-a", project.base))


def _set_status(project: sup.Project) -> None:
    runtime.set_run_status(project.store(), RUN, RunStatus.RUNNING, "goes on")


def _cancel(project: sup.Project) -> None:
    answered = project.cancel("terminal", RUN)
    assert answered.code != 0, f"the cancel reported success: {answered}"
    assert '"status": "cancelled"' not in answered.out


@pytest.mark.parametrize(
    ("write", "refusal_is_raised"),
    [(_add_workspace, True), (_set_status, True), (_cancel, False)],
    ids=["record_workspace", "set_run_status", "cancel-command"])
def test_a_writer_whose_record_keeps_changing_is_refused_and_leaves_nothing(
        project, monkeypatch, write, refusal_is_raised):
    # covers: DK-900f-2-ii
    # angle: discrimination
    before = project.saved()
    others = _keep_changing(monkeypatch)

    try:
        write(project)
    except runtime.RunRecordContended as exc:
        assert RUN in str(exc)
        assert "changed" in str(exc)
    else:
        assert not refusal_is_raised, "the writer was told that it succeeded"

    assert 2 <= len(others) < INTERFERENCE_LIMIT, f"{len(others)} attempts"
    assert all(others), "an interfering write was not accepted"
    after = project.saved()
    assert not after.get("workspaces")
    assert after["status"] == before["status"] == "waiting_human"
    assert after["cancel"] is None
    assert after.get("last_status_change") == before.get("last_status_change")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first tests of overlapping writers. (#DK-900f-2-ii)
# ====================================================================
