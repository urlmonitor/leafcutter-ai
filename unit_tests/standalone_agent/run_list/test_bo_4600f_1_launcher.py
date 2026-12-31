"""Red-first reachability tests of BO-4600f-1 and -iii through the installed launcher."""

from __future__ import annotations

import json

import pytest

from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import snapshot
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator
#: Atlas asks with exactly these arguments (leafcutter-web/lib/run-control/run-command.ts).
ATLAS_CALL = ["list"]


def _figures(stdout: str) -> dict:
    listing = json.loads(stdout)
    return {run_id: (view.readable(listing, run_id)["name"],
                     view.readable(listing, run_id)["progress"],
                     view.readable(listing, run_id)["waiting_for"])
            for run_id in (view.HUB, view.BUILD, view.NO_SUBJECT)}


def test_three_callers_receive_the_same_names_progress_and_waiting_lines(deployed, tmp_path):
    # covers: BO-4600f-1
    # angle: reachability
    """Agent session, Atlas and terminal get the values of the criteria."""
    from kernel.graphs.cli import COMMANDS

    assert ATLAS_CALL[0] in COMMANDS
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        view.write_hub(log_root)
        view.write_build(log_root)
        view.write_no_subject(log_root)
        answers = []
        for extra in ({"CLAUDECODE": "1"}, {}, {}):
            done = launch(deployed, ATLAS_CALL, tmp_path, extra_env=extra)
            assert done.returncode == 0, (done.stdout, done.stderr)
            answers.append(_figures(done.stdout))

    assert answers[0] == answers[1] == answers[2]
    name, progress, waiting = answers[0][view.HUB]
    assert (name, progress) == (view.HUB_NAME, view.progress(4, 19))
    assert waiting and "the person" in waiting.lower() and "Review the mock data" in waiting
    assert answers[0][view.BUILD][:2] == (view.BUILD_NAME, view.progress(2, 7))
    assert answers[0][view.NO_SUBJECT][:2] == (view.NO_SUBJECT, view.progress(5, 13))


def test_launcher_list_survives_an_unreadable_run(deployed, tmp_path):
    # covers: BO-4600f-1-iii
    # angle: reachability
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        view.write_cut_off(log_root)
        view.write_hub(log_root)
        before = snapshot(log_root)
        done = launch(deployed, ["list"], tmp_path)
        after = snapshot(log_root)

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "Traceback" not in done.stderr
    assert after == before
    listing = json.loads(done.stdout)
    assert len(listing["runs"]) == 2
    broken = view.entries(listing)[view.BROKEN]
    assert "progress" in broken and broken["progress"] is None
    hub = view.readable(listing, view.HUB)
    assert (hub["name"], hub["progress"]) == (view.HUB_NAME, view.progress(4, 19))
