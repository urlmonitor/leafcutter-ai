"""DK-900f-1-v: a passed-on answer at the gates of real planning and build runs."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any

import pytest

from tests.kernel.integration.build_run.merge_question import _support as mq
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.run_relay import _support as rel
from unit_tests.standalone_agent.run_list._run_list_install import launch

pytestmark = pytest.mark.shared_layout_reader


def _relay(run: Any, answer: dict[str, str], said_at: str = rel.SAID
           ) -> tuple[int, dict[str, Any]]:
    """Pass an answer on to a real run, from a Claude Code session."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CLAUDECODE", "1")
        return run.command("relay", run.run_id, run.interaction_id, "0",
                           stdin=rel.body(answer, said_at=said_at))


def test_relayed_approval_of_the_last_planning_gate_completes_the_run(waiting):
    # covers: DK-900f-1-v
    # angle: reachability
    """Through bin/leafcutter of the install, with the install's own worker."""
    run = waiting("test_design")
    approval = {"choice_id": "approve", "free_text": "priority: critical"}

    done = launch(run.project.install, ["relay", run.run_id, run.interaction_id, "0"],
                  run.project.workspace, extra_env={"CLAUDECODE": "1"},
                  stdin=rel.body(approval))

    assert done.returncode == 0, (done.stdout, done.stderr)
    assert json.loads(done.stdout)["channel"] == "relayed"
    assert run.settled() == "completed", run.record().failure
    stored = run.project.stored("UXP-1000a-1")
    assert (stored["readiness"], stored["priority"]) == ("approved", "critical")
    shown = launch(run.project.install, ["status", run.run_id], run.project.workspace)
    (item,) = json.loads(shown.stdout)["relayed_answers"]
    assert (item["answer"], item["words"]) == (approval, rel.WORDS)


def test_relayed_approval_is_refused_when_the_shown_files_changed(waiting):
    # covers: DK-900f-1-v
    # angle: criterion
    run = waiting("mockdata")
    steps = run.node_ids()
    draft = run.project.workspace / sup.MOCK_DATA_FILE
    draft.write_text(draft.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    expected = run.submit({"choice_id": "approve"})

    code, answer = _relay(run, {"choice_id": "approve"})

    assert (code, answer) == expected and answer["reason"]["code"] == "answer_refused"
    run.assert_nothing_recorded(steps)


@mq.LINUX_ONLY
def test_relayed_merge_merges_the_pull_request_once(started):
    # covers: DK-900f-1-v
    # angle: criterion
    run = started()
    run.ask()
    seen = run.github.pull(mq.NUMBER)["head"]

    code, answer = _relay(run, {"choice_id": "merge"})
    assert (code, answer["reason"]["code"]) == (2, "words_before_question"), answer
    assert not run.ledger().exists()
    run.assert_nothing_merged()

    code, answer = _relay(run, {"choice_id": "merge"}, datetime.now(UTC).isoformat())

    assert (code, answer.get("channel")) == (0, "relayed"), answer
    assert run.settled() == "completed", run.record().failure
    assert [(call["number"], call["match_head"]) for call in run.merges()] == [(mq.NUMBER, seen)]
    assert len(run.merge_calls()) == 1 and run.main_head() == seen
