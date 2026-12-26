"""Red-first tests of BO-4600f-1: name, progress, waiting line and failure of a list entry."""

from __future__ import annotations

import subprocess
import sys
import sqlite3

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import (
    ROOT,
    make_install,
    ok,
    snapshot,
    write_question,
    write_run,
)

_PROBE = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from kernel.standalone_agent import providers
from kernel.standalone_agent.cli import main
calls = []
for name in list(providers._FAMILIES):
    providers._FAMILIES[name] = lambda *a, _name=name: calls.append(_name)
code = main(["list"], install_root=Path(sys.argv[2]))
loaded = [m for m in sys.modules if m.split(".")[0] == "langgraph"
          or m.startswith("kernel.scheduler")]
sys.stderr.write("LOADED=" + json.dumps(sorted(loaded) + calls))
sys.exit(code)
"""


def test_planning_run_carries_name_progress_and_waiting_line(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: criterion
    """The waiting planning run; a run waiting for a host node names the other addressee."""
    install, log_root = make_install(tmp_path)
    view.write_hub(log_root)
    host_steps = view.steps_of("done", "waiting_host", "pending")
    host_steps[1]["label"] = "Draft the mockups"
    write_run(log_root, "gr-plan-00000007", RunStatus.WAITING_HOST, route="plan-feature",
              run_kind="planning", subject="plant badges", steps=host_steps)

    listing = ok(["list"], install, capsys)

    entry = view.readable(listing, view.HUB)
    assert entry["name"] == view.HUB_NAME
    assert entry["progress"] == view.progress(4, 19)
    line = entry["waiting_for"]
    assert line and "the person" in line.lower() and "Review the mock data" in line, line
    host = view.readable(listing, "gr-plan-00000007")["waiting_for"]
    assert host and "agent session" in host.lower() and "Draft the mockups" in host, host


def test_build_run_gets_its_own_verb_and_total(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: criterion
    install, log_root = make_install(tmp_path)
    view.write_build(log_root)

    entry = view.readable(ok(["list"], install, capsys), view.BUILD)

    assert entry["name"] == view.BUILD_NAME
    assert entry["progress"] == view.progress(2, 7)
    assert entry["waiting_for"] is None, "a running run waits for nothing"


def test_run_without_subject_is_named_by_its_run_id(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: boundary
    """No subject field, an empty subject, and a run without a step list (progress unknown)."""
    install, log_root = make_install(tmp_path)
    view.write_no_subject(log_root)
    write_run(log_root, "pf-20261222-0000", route="plan-feature", run_kind="planning",
              subject="", steps=view.steps_of("done", "pending"))
    write_run(log_root, "wf_799e0215-411")

    listing = ok(["list"], install, capsys)

    entry = view.readable(listing, view.NO_SUBJECT)
    assert entry["name"] == view.NO_SUBJECT
    assert entry["progress"] == view.progress(5, 13)
    assert view.readable(listing, "pf-20261222-0000")["name"] == "pf-20261222-0000"
    old = view.readable(listing, "wf_799e0215-411")
    assert old["name"] == "wf_799e0215-411"
    assert old["progress"] is None, "no recorded step list is not 0 of 0"


def test_skipped_step_counts_finished_and_pending_does_not(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: boundary
    install, log_root = make_install(tmp_path)
    steps = view.steps_of("done", "done", "skipped", "running", "waiting_human", "failed",
                          "pending", "pending")
    write_run(log_root, "gr-plan-00000001", route="plan-feature", run_kind="planning",
              subject="counting", steps=steps)

    entry = view.readable(ok(["list"], install, capsys), "gr-plan-00000001")

    assert entry["progress"] == view.progress(3, 8)


def test_list_entry_carries_failure_restartable_and_never_as_a_marker(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: boundary
    install, log_root = make_install(tmp_path)
    expected = {"pf-20261222-7e20": {"restartable": True},
                "pf-20261221-9c3e": {"restartable": False}, "pf-20261220-0001": None}
    for run_id, block in expected.items():
        extra = {"failure": view.failure(**block)} if block else {}
        write_run(log_root, run_id, RunStatus.FAILED, **extra)

    listing = ok(["list"], install, capsys)

    for run_id, block in expected.items():
        entry = view.readable(listing, run_id)
        assert entry["status"] == "failed"
        assert entry["failure"] == block, run_id
        assert "restartable" not in entry["markers"]


def test_listing_starts_no_step_calls_no_model_and_changes_no_file(tmp_path):
    # covers: BO-4600f-1
    # angle: criterion
    """A listing that gives the figures, in its own process, loads nothing that runs a step."""
    install, log_root = make_install(tmp_path)
    view.write_hub(log_root)
    view.write_build(log_root)
    paths_before = sorted(p.relative_to(log_root).as_posix() for p in log_root.rglob("*"))
    files_before = snapshot(log_root)

    done = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", _PROBE, str(ROOT), str(install)],
        capture_output=True, encoding="utf-8", errors="replace", timeout=300, check=False)

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert done.stderr.rsplit("LOADED=", 1)[1] == "[]", done.stderr
    assert sorted(p.relative_to(log_root).as_posix() for p in log_root.rglob("*")) == paths_before
    assert snapshot(log_root) == files_before
    assert view.HUB_NAME in done.stdout and view.BUILD_NAME in done.stdout, done.stdout


def test_run_status_carries_the_whole_recorded_open_failure(tmp_path, capsys, monkeypatch):
    # covers: BO-4600f-1
    # angle: seam
    """Contract with BO-4600g-3-ii: eight keys, as recorded, from the run record only."""
    install, log_root = make_install(tmp_path)
    remedy = "Codex is not signed in.\n" + "Run the sign-in command and continue. " * 8
    full = view.failure(restartable=True, provider="codex", remedy=remedy,
                        artifact_paths=["author-ba/attempt-1/answer.json",
                                        "author-ba/attempt-1/draft.yaml"])
    bare = view.failure(restartable=False, kind="crashed", code="step_crashed")
    recorded = {
        "pf-20261222-7e20": (RunStatus.FAILED, full),
        "pf-20261221-9c3e": (RunStatus.FAILED, bare),
        "pf-20261220-0001": (RunStatus.FAILED, None),
        "pf-20261220-0002": (RunStatus.WAITING_HUMAN, full),
    }
    for run_id, (status, block) in recorded.items():
        store = write_run(log_root, run_id, status, **({"failure": block} if block else {}))
        if status is RunStatus.WAITING_HUMAN:
            write_question(store, run_id)
        (store.run_dir(run_id) / "checkpoints.sqlite").write_bytes(b"not a database")

    def no_database(*_args, **_kwargs):
        pytest.fail("status opened a database")

    monkeypatch.setattr(sqlite3, "connect", no_database)
    keys = ("node", "kind", "code", "attempt", "remedy", "restartable", "provider",
            "artifact_paths")

    for run_id, (_, block) in recorded.items():
        shown = ok(["status", run_id], install, capsys)["failure"]
        if block is None:
            assert shown is None, run_id
        else:
            assert shown == {key: block.get(key) for key in keys}, run_id
