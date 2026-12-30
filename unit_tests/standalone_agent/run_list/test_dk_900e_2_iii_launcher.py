"""DK-900e-2-iii through the installed launcher: `leafcutter index-status`."""

from __future__ import annotations

import json
import socket

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import QUESTION_ID, states, write_question, write_run
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator
SESSIONS = {"agent-session": {"CLAUDECODE": "1"}, "terminal": {}}


def _answer(done):
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert done.stderr == ""
    return json.loads(done.stdout)


@pytest.mark.parametrize("session", SESSIONS)
def test_unconfigured_index_status_is_unavailable_not_configured(deployed, tmp_path, session):
    # covers: DK-900e-2-iii
    # angle: reachability
    """The config as it is shipped names no index."""
    done = launch(deployed, ["index-status"], tmp_path, extra_env=SESSIONS[session])
    assert _answer(done) == {
        "state": "unavailable", "reason_code": "disabled", "reason": "not configured"}


@pytest.mark.parametrize("session", SESSIONS)
def test_a_dead_address_is_named_while_list_and_status_keep_working(deployed, tmp_path, session):
    # covers: DK-900e-2-iii
    # angle: reachability
    override = tmp_path / "kernel.json"
    override.write_text('{"knowledge": {"backend": "neo4j"}}', encoding="utf-8")
    with (socket.socket() as taken,
          declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root):
        taken.bind(("127.0.0.1", 0))  # bound and not listening: every connection is refused
        address = f"bolt://localhost:{taken.getsockname()[1]}"
        env = {**SESSIONS[session], "LEAFCUTTER_KERNEL_CONFIG": str(override),
               "LEAFCUTTER_NEO4J_URI": address}
        write_run(log_root, "gr-build-0301", RunStatus.COMPLETED)
        write_question(write_run(log_root, "gr-plan-0203", RunStatus.WAITING_HUMAN),
                       "gr-plan-0203")
        index, listing, status = (
            _answer(launch(deployed, argv, tmp_path, extra_env=env))
            for argv in (["index-status"], ["list"], ["status", "gr-plan-0203"]))
    assert index == {"state": "unavailable", "reason_code": "unreachable",
                     "reason": "not reachable", "address": address}
    assert states(listing) == {"gr-build-0301": "completed", "gr-plan-0203": "waiting_human"}
    assert status["status"] == "waiting_human"
    assert [p["interaction_id"] for p in status["pending_interactions"]] == [QUESTION_ID]
