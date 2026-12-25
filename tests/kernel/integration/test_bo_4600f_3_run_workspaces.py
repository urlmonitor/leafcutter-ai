"""
MODULE: tests.kernel.integration.test_bo_4600f_3_run_workspaces
GOAL: Red-first tests of BO-4600f-3: the run list and status name every workspace of a run with
    the kind and state the workspace maker gives.
BUSINESS CONTEXT: A person must see where each piece of work is being done without the reading
    ever making, changing or clearing a workspace.
ARCHITECTURE: Recorded workspaces are written into run.json as `workspaces[{kind, slug, branch,
    path}]`; the maker is a fake <install>/scripts/worktree.py. The writing side is fixed as
    kernel.graphs.runtime.record_workspace(run_store, run_id, maker_answer).
"""

from __future__ import annotations

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import (
    make_install,
    maker_calls,
    ok,
    set_maker_answer,
    snapshot,
    write_run,
)

FINALIZE = "fin-atlas-localhost-bind-20261222"
BUILD = "pf-tq-700-run-tests-20261221"
DECISION = "run-3e91d07a5c2b48f1"
KINDS = ("ticket", "feature", "ac", "fastlane", "epic", "scratch")


def _recorded(kind, slug, branch, path):
    return {"kind": kind, "slug": slug, "branch": branch, "path": path}


def _listed(entry, state="ready"):
    """One entry of the maker's list answer (docs/reference/workspace-maker-answer.md)."""
    return {"kind": entry["kind"], "slug": entry["slug"], "branch": entry["branch"],
            "workspace_path": entry["path"], "workspace_path_posix": entry["path"],
            "state": state}


def _both_answers(run_id, install, capsys):
    """Return (list entry, status object) of one run."""
    entries = [e for e in ok(["list"], install, capsys)["runs"] if e["run_id"] == run_id]
    assert len(entries) == 1
    return entries[0], ok(["status", run_id], install, capsys)


@pytest.fixture(autouse=True)
def _outside_the_checkout(tmp_path, monkeypatch):
    """Run every case from a folder outside the checkout."""
    monkeypatch.chdir(tmp_path)


def test_finalize_run_names_both_cleared_workspaces_in_order(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: criterion
    """Both recorded workspaces are named in order, cleared, with the recorded folder."""
    install, log_root = make_install(tmp_path)
    authoring = _recorded("ac", "atlas-localhost-bind", "ac/atlas-localhost-bind",
                          str(tmp_path / "elsewhere" / "folder-one"))
    scratch = _recorded("scratch", "finalize-copy", None, str(tmp_path / "other" / "folder-two"))
    write_run(log_root, FINALIZE, RunStatus.COMPLETED, workspaces=[authoring, scratch])
    set_maker_answer(install / "scripts", [])

    expected = [dict(authoring, state="cleared", state_reason=None),
                dict(scratch, state="cleared", state_reason=None)]
    for answer in _both_answers(FINALIZE, install, capsys):
        assert answer["workspaces"] == expected


def test_ready_workspace_carries_kind_branch_folder_and_state(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: criterion
    """The build run gets its own workspace only, ready, with its branch and folder."""
    install, log_root = make_install(tmp_path)
    mine = _recorded("ac", "tq-700-run-tests", "ac/tq-700-run-tests", str(tmp_path / "ws-mine"))
    other = _recorded("feature", "unrelated", "feature/unrelated", str(tmp_path / "ws-other"))
    write_run(log_root, BUILD, RunStatus.RUNNING, workspaces=[mine])
    set_maker_answer(install / "scripts", [_listed(other), _listed(mine)])

    for answer in _both_answers(BUILD, install, capsys):
        assert answer["workspaces"] == [dict(mine, state="ready", state_reason=None)]
        assert answer["branch"] == "ac/tq-700-run-tests"


def test_run_without_workspace_gives_empty_set_and_no_branch(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: boundary
    """A decision run has [] and a null branch beside a run that does have a workspace."""
    install, log_root = make_install(tmp_path)
    mine = _recorded("ac", "tq-700-run-tests", "ac/tq-700-run-tests", str(tmp_path / "ws-mine"))
    write_run(log_root, BUILD, RunStatus.RUNNING, workspaces=[mine])
    write_run(log_root, DECISION, RunStatus.RUNNING)
    set_maker_answer(install / "scripts", [_listed(mine)])

    for answer in _both_answers(DECISION, install, capsys):
        assert answer["workspaces"] == []
        assert answer["branch"] is None
    for answer in _both_answers(BUILD, install, capsys):
        assert len(answer["workspaces"]) == 1


def test_maker_states_map_exactly_to_the_four_states(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: boundary
    """ready, incomplete, half-cleared and absent map exactly; all six kinds come through."""
    install, log_root = make_install(tmp_path)
    cases = [("ready", "ready"), ("incomplete", "creating"), ("half-cleared", "clearing"),
             (None, "cleared")]
    recorded, listed, expected = [], [], []
    for kind in KINDS:
        for maker_state, state in cases:
            slug = f"{kind}-{state}"
            branch = None if kind == "scratch" else f"{kind}/{slug}"
            entry = _recorded(kind, slug, branch, str(tmp_path / slug))
            recorded.append(entry)
            if maker_state is not None:
                listed.append(_listed(entry, maker_state))
            expected.append(dict(entry, state=state, state_reason=None))
    write_run(log_root, BUILD, RunStatus.RUNNING, workspaces=recorded)
    set_maker_answer(install / "scripts", listed)

    for answer in _both_answers(BUILD, install, capsys):
        assert answer["workspaces"] == expected


def test_maker_that_cannot_say_gives_no_state_and_a_reason(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: failure
    """A failed, refused, erroring or unmapped answer gives state null with a reason."""
    install, log_root = make_install(tmp_path)
    mine = _recorded("ac", "tq-700-run-tests", "ac/tq-700-run-tests", str(tmp_path / "ws-mine"))
    gone = _recorded("scratch", "tmp", None, str(tmp_path / "ws-gone"))
    write_run(log_root, BUILD, RunStatus.RUNNING, workspaces=[mine, gone])
    cases = {
        "call fails": ({"stdout": "", "exit_code": 1}, 2),
        "refused": ({"status": "refused", "exit_code": 2}, 2),
        "error": ({"status": "error", "exit_code": 1}, 2),
        "unmapped state": ({"workspaces": [_listed(mine, "exploded")]}, 1),
    }
    for name, (answer_spec, unknown_count) in cases.items():
        set_maker_answer(install / "scripts", **answer_spec)
        for answer in _both_answers(BUILD, install, capsys):
            workspaces = answer["workspaces"]
            assert [w["slug"] for w in workspaces] == ["tq-700-run-tests", "tmp"], name
            for workspace in workspaces[:unknown_count]:
                assert workspace["state"] is None, name
                assert workspace["state_reason"], name
            if unknown_count == 1:  # absent from an ok answer is still cleared
                assert workspaces[1]["state"] == "cleared", name


def test_reading_workspaces_only_calls_the_read_only_maker_verb_once(tmp_path, capsys):
    # covers: BO-4600f-3
    # angle: criterion
    """One `list` call per run list, never ensure or remove, and nothing on disk changes."""
    install, log_root = make_install(tmp_path)
    folder = tmp_path / "ws-mine"
    folder.mkdir()
    (folder / "work.txt").write_text("unsent", encoding="utf-8")
    mine = _recorded("ac", "mine", "ac/mine", str(folder))
    gone = _recorded("scratch", "gone", None, str(tmp_path / "ws-gone"))
    write_run(log_root, BUILD, RunStatus.RUNNING, workspaces=[mine, gone])
    write_run(log_root, FINALIZE, RunStatus.COMPLETED, workspaces=[mine])
    scripts = install / "scripts"
    set_maker_answer(scripts, [_listed(mine)])
    before_runs, before_folder = snapshot(log_root), snapshot(folder)

    assert len(ok(["list"], install, capsys)["runs"]) == 2
    calls = maker_calls(scripts)
    assert len(calls) == 1
    assert "list" in calls[0]
    ok(["status", BUILD], install, capsys)
    calls = maker_calls(scripts)
    assert len(calls) == 2
    assert not [c for c in calls if {"ensure", "remove"} & set(c)]
    assert snapshot(log_root) == before_runs
    assert snapshot(folder) == before_folder
    assert not (tmp_path / "ws-gone").exists()


def test_workspace_from_the_maker_answer_is_written_to_run_json(tmp_path):
    # covers: BO-4600f-3
    # angle: real_artifact
    """kind, slug, branch and path of an ok maker answer are persisted in run.json."""
    from kernel.graphs import runtime
    from kernel.persistence.run_store import FileRunStore

    _, log_root = make_install(tmp_path)
    store = write_run(log_root, BUILD, RunStatus.RUNNING)
    folder = str(tmp_path / "a-folder-unlike-the-slug")
    answer = {"schema_version": 1, "status": "ok", "code": "OK", "verb": "ensure",
              "kind": "ac", "slug": "tq-700-run-tests", "branch": "ac/another-branch-name",
              "workspace_path": folder, "workspace_path_posix": folder,
              "worktree_path": folder}

    runtime.record_workspace(store, BUILD, answer)

    record = FileRunStore(log_root).get_run(BUILD)
    assert record.model_dump(mode="json")["workspaces"] == [
        _recorded("ac", "tq-700-run-tests", "ac/another-branch-name", folder)]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#BO-4600f-3)
# ====================================================================
