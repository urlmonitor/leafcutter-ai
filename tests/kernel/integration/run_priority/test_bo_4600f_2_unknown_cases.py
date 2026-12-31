"""BO-4600f-2 / -ii: what is not known reads unknown, never "none" or another repository's
priority: criteria ids that were never recorded, a folder that is no repository of its own, and
a damaged commit or folder object."""

from __future__ import annotations

import stat
from typing import Any

import pytest

from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.integration.run_view import _support as sup
from tests.kernel.run_list_support import make_install, ok

_STARTED = "2026-12-22T07:00:00Z"
_FIRST, _SECOND = "gr-plan-00000001", "gr-plan-00000002"


def _lose_criteria_writes(monkeypatch: Any) -> dict[str, bool]:
    """Refuse every write that changes a run's criteria ids while the switch is on."""
    switch = {"on": True, "fired": False}
    real = FileRunStore.compare_and_update

    def compare(store: FileRunStore, record: Any, revision: int) -> bool:
        if switch["on"] and record.ac_ids != store.get_run(record.run_id).ac_ids:
            switch["fired"] = True
            message = "replacing run.json is refused"
            raise PermissionError(message)
        return real(store, record, revision)

    monkeypatch.setattr(FileRunStore, "compare_and_update", compare)
    return switch


@pytest.mark.shared_layout_reader
def test_run_whose_criteria_ids_were_never_recorded_reads_unknown_not_none(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-2-ii
    # angle: failure
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    switch = _lose_criteria_writes(monkeypatch)

    planning.run_to_end(project)

    assert switch["fired"] and project.record().ac_ids is None, project.record().ac_ids
    entry, _status = sup.shown(project.install, planning.RUN_ID, capsys)
    assert (entry["priority"], entry["priority_status"]) == (None, "unknown"), entry
    assert entry["priority_reason"]["code"] == "not_recorded"


@pytest.mark.shared_layout_reader
def test_ids_lost_on_the_way_are_recorded_by_the_next_write_that_succeeds(
    shared_reference_layout, tmp_path_factory, monkeypatch,
):
    # covers: BO-4600f-2
    # angle: failure
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    outcome = planning.start(project)
    switch = _lose_criteria_writes(monkeypatch)
    while outcome.gate.stage != "test_design":
        outcome = planning.answer(project, outcome)
    assert switch["fired"] and not project.record().ac_ids
    switch["on"] = False

    assert planning.answer(project, outcome).status == "completed"

    state = planning.graph().read_planning_state(planning.RUN_ID, install_root=project.install)
    assert sorted(project.record().ac_ids) == sorted(state["ac_ids"]) and state["ac_ids"]


def _listed(install, log_root, capsys, runs: dict[str, str], **extra: Any) -> dict[str, Any]:
    """Write the runs ({run_id: branch}), each with UXP-1-1, and return the entries."""
    for run_id, branch in runs.items():
        ranks.write_ranked(log_root, run_id, _STARTED, ["UXP-1-1"], branch=branch, **extra)
    return view.entries(ok(["list"], install, capsys))


def test_project_folder_without_git_never_reads_the_repository_around_it(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: discrimination
    ranks.make_repo(tmp_path, {"UXP-1-1": "critical"})
    install, log_root = make_install(tmp_path)

    entry = _listed(install, log_root, capsys, {_FIRST: "main"})[_FIRST]

    assert (entry["priority"], entry["priority_status"]) == (None, "unknown"), entry
    assert entry["priority_reason"]["code"] == "criteria_unreadable"


def test_leftover_workspace_folder_never_reads_the_repository_around_it(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: discrimination
    install, log_root = make_install(tmp_path)
    ranks.make_repo(install.parent, {"UXP-1-1": "low"})
    ranks.make_repo(tmp_path / "other", {"UXP-1-1": "low"}, {"ac/x": {"UXP-1-1": "critical"}})
    leftover = tmp_path / "other" / "leftover"
    leftover.mkdir()

    entry = _listed(install, log_root, capsys, {_FIRST: "ac/x"},
                    work_folder=str(leftover))[_FIRST]

    assert entry["priority"] == "low", entry
    assert entry["priority_basis"]["read_from"] == "origin/main"


def _lose_object(project, name: str) -> None:
    """Delete the loose object `name` resolves to."""
    oid = ranks.git(project, "rev-parse", name).strip()
    stored = project / ".git" / "objects" / oid[:2] / oid[2:]
    stored.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes objects read-only
    stored.unlink()


def _read_unknown(entry: dict[str, Any]) -> None:
    assert (entry["priority"], entry["priority_status"]) == (None, "unknown"), entry
    assert entry["priority_reason"]["code"] == "criteria_unreadable"


def test_missing_commit_object_makes_only_its_own_run_unknown(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: failure
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, {"UXP-1-1": "low"},
                              {"ac/broken": {"UXP-1-1": "high"}})
    _lose_object(project, "ac/broken")

    by_id = _listed(install, log_root, capsys, {_FIRST: "ac/broken", _SECOND: "main"})

    _read_unknown(by_id[_FIRST])
    assert by_id[_SECOND]["priority"] == "low", by_id[_SECOND]


def test_missing_folder_object_spoils_only_the_runs_that_need_it(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: discrimination
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, {"UXP-1-1": "low"})
    other = project / ranks.AC_STORE / "other"
    other.mkdir()
    (other / "UXP-2-1.yaml").write_text("id: UXP-2-1\npriority: high\n", encoding="utf-8")
    ranks.commit(project, "a second folder")
    ranks.git(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    _lose_object(project, f"main:{ranks.AC_STORE}/other")
    ranks.write_ranked(log_root, _FIRST, _STARTED, ["UXP-2-1"])
    ranks.write_ranked(log_root, _SECOND, _STARTED, ["UXP-1-1"])  # same branch, other folder

    by_id = view.entries(ok(["list"], install, capsys))

    _read_unknown(by_id[_FIRST])
    assert by_id[_SECOND]["priority"] == "low", by_id[_SECOND]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: Red-first tests of the second review's small findings; the
#   coordinator asked the coder to write them. (#BO-4600f-2)
# ====================================================================
