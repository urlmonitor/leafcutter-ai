"""Red-first test of DK-900e-2-iv through the installed launcher."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.run_list._runs import (
    ANSWERED,
    CUT_NAME,
    NAME,
    PARTIAL,
    STOPPED,
    UNNAMED,
    WAITING_AGENT,
    WAITING_RESEARCHED,
    six_runs,
)
from tests.kernel.run_list_support import snapshot
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator
EXPECTED = {
    WAITING_RESEARCHED: ("waiting_human", NAME), WAITING_AGENT: ("waiting_host", NAME),
    ANSWERED: ("running", NAME), STOPPED: ("failed", CUT_NAME), PARTIAL: ("failed", NAME),
    UNNAMED: ("completed", UNNAMED),
}
COMMANDS = (["list"], ["status", WAITING_RESEARCHED], ["status", STOPPED])


def test_session_and_terminal_get_the_same_list_and_status_through_the_installed_launcher(
    deployed, tmp_path,
):
    # covers: DK-900e-2-iv
    # angle: reachability
    folders = [tmp_path / "session-worktree", tmp_path / "main-checkout"]
    for folder in folders:
        folder.mkdir()
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        six_runs(log_root)
        before = snapshot(log_root)
        answers = []
        for folder, extra in zip(folders, ({"CLAUDECODE": "1"}, {"CLAUDECODE": ""}), strict=True):
            outputs = []
            for argv in COMMANDS:
                done = launch(deployed, argv, folder, extra_env=extra)
                assert done.returncode == 0, (argv, done.stdout, done.stderr)
                outputs.append(json.loads(done.stdout))
            answers.append(outputs)
        assert snapshot(log_root) == before
    assert answers[0] == answers[1]
    listing, waiting, stopped = answers[0]
    assert {e["run_id"]: (e["status"], e["name"]) for e in listing["runs"]} == EXPECTED
    assert waiting["name"] == NAME
    assert waiting["where_to_answer"] == {"terminal": None, "atlas": None, "reason": {
        "code": "no_terminal_answer_command",
        "text": "This install has no terminal answer command."}}
    assert stopped["status"] == "failed" and stopped["reason"]["code"] == "no_capability"
