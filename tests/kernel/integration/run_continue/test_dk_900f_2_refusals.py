"""DK-900f-2: what `resume` does not continue, each by name and with nothing changed."""

from __future__ import annotations

import subprocess

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.resuming import workspace
from tests.conftest import load_fixture
from tests.kernel.integration.run_continue import _support as sup
from tests.kernel.run_list_support import call, make_install, set_maker_answer, write_run

pytestmark = pytest.mark.shared_layout_reader


@pytest.mark.parametrize("case", load_fixture("dk_900f_2_stopped_states"),
                         ids=lambda case: case["status"])
def test_a_run_that_did_not_stop_is_refused_naming_its_state(tmp_path, capsys, case):
    # covers: DK-900f-2
    # angle: failure
    install, log_root = make_install(tmp_path)
    write_run(log_root, "gr-build-0001", RunStatus(case["status"]), run_kind="build")
    folder = log_root / "runs" / "gr-build-0001"
    before = {path.name: path.read_bytes() for path in folder.iterdir()}

    code, answer, _ = call(["resume", "gr-build-0001"], install, capsys)

    assert (code, answer["reason"]["code"]) == (2, case["code"]), answer
    assert case["names"] in answer["reason"]["text"], answer
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_a_run_with_a_saved_step_and_no_fingerprint_is_refused(build_run):
    # covers: DK-900f-2
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    record = run.record()
    run.project.store().update_run(record.model_copy(update={"route_fingerprint": None}))
    before = run.files()

    code, answer = run.command("resume", run.run_id)

    assert (code, answer["reason"]["code"]) == (2, "route_fingerprint_missing"), answer
    assert run.files() == before and len(run.starts()) == 1
    status = run.status()
    assert (status["process_alive"], status["can_continue"]) == (False, False), status


def test_a_workspace_that_is_gone_or_switched_is_refused_and_nothing_changes(build_run):
    # covers: DK-900f-2
    # angle: failure
    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)
    place = run.project.workspace
    branch = subprocess.run(["git", "-C", str(place), "branch", "--show-current"],
                            capture_output=True, text=True, check=True).stdout.strip()
    events = run.project.store().read_events(run.run_id)

    subprocess.run(["git", "-C", str(place), "checkout", "-q", "-b", "someone-else"], check=True)
    code, switched = run.command("resume", run.run_id)
    subprocess.run(["git", "-C", str(place), "checkout", "-q", branch], check=True)
    place.rename(place.with_name("moved-away"))
    gone_code, gone = run.command("resume", run.run_id)
    place.with_name("moved-away").rename(place)

    for found_code, answer in ((code, switched), (gone_code, gone)):
        assert (found_code, answer["reason"]["code"]) == (2, "workspace_unavailable"), answer
    assert "someone-else" in switched["reason"]["text"], switched
    assert run.project.store().read_events(run.run_id) == events and len(run.starts()) == 1
    run.resume()
    assert run.settled() == "waiting_host", (run.record().failure, run.log())


def test_a_failed_restartable_run_is_continued_by_the_command_status_names(build_run):
    # covers: DK-900f-2
    # angle: seam
    from kernel.persistence.base import NodeFailure

    run = build_run(sup.GREEN_GATE)
    run.kill()
    run.hold_at(None)
    failure = NodeFailure(
        node="green_gate", kind="crashed", code="step_crashed", attempt=1, handling="M3",
        restartable=True, remedy="fix it", input_fingerprint="sha256:00")
    run.project.store().update_run(run.record().model_copy(
        update={"status": RunStatus.FAILED, "failure": failure}))
    status = run.status()
    assert status["resume_command"] == f"leafcutter resume {run.run_id}", status
    assert (status["process_alive"], status["can_continue"]) == (None, True), status

    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())


@pytest.mark.parametrize("status", ["ok", "refused"])
def test_a_workspace_of_the_maker_is_ensured_again_before_the_step(tmp_path, status):
    # covers: DK-900f-2
    # angle: seam
    place = tmp_path / "workspace"
    subprocess.run(["git", "init", "-q", "-b", "work", str(place)], check=True)
    scripts = tmp_path / "install" / "scripts"
    set_maker_answer(scripts)
    (scripts / "worktree.py").write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "log = Path(__file__).with_name('calls.jsonl')\n"
        "log.open('a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "found = {'status': 'ok', 'marker': {'kind': 'fastlane', 'slug': 's'}}\n"
        f"made = {{'status': '{status}', 'code': 'WORK_AT_RISK', 'message': 'no'}}\n"
        "print(json.dumps(found if sys.argv[1] == 'locate' else made))\n", encoding="utf-8")

    if status == "ok":
        workspace.ensure(tmp_path / "install", place, "work")
    else:
        with pytest.raises(workspace.WorkspaceUnavailable, match="WORK_AT_RISK"):
            workspace.ensure(tmp_path / "install", place, "work")

    calls = (scripts / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    assert [line.split('"')[1] for line in calls] == ["locate", "ensure"], calls
