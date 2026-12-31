"""BO-4600i-1-vii: a merge answer merges nothing when the pull request can no longer be merged.

A red or unreadable required check also stops the merge (BO-4600i-1-i requires it). Which state the
run is in afterwards (failed, or asking again) is left open here; for a request closed elsewhere
also completed, as BO-4600i-1-ii will have it.
"""

from __future__ import annotations

import re

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.merge_question import _step as step
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]

CASES = {
    "closed_elsewhere": r"\bclosed\b",
    "conflict": r"conflict",
    "check_red_after_the_question": r"\blint\b",
    "check_red_already_when_asked": r"\blint\b",
    "checks_unreadable_after_the_question":
        r"unreadable|(cannot|can't|could not) be read|(cannot|could not) read",
}


@pytest.mark.parametrize("case", list(CASES))
def test_a_merge_answer_merges_nothing_when_the_pull_request_cannot_be_merged(case, started):
    # covers: BO-4600i-1-vii
    # angle: failure
    run = started()
    red = ("lint",) if case == "check_red_already_when_asked" else ()
    gate = run.ask(failed=red)
    if case == "closed_elsewhere":
        run.github.closed_elsewhere(mq.NUMBER)
    elif case == "conflict":
        run.github.conflict(mq.NUMBER)
    elif case == "check_red_after_the_question":
        run.show_checks(len(run.required), failed=("lint",))
    elif case == "checks_unreadable_after_the_question":
        run.github.change(faults={"check-runs": "forbidden"})
    main = run.main_head()

    submitted = run.submit({"choice_id": "merge"}, channel="atlas")
    status = run.settled()

    assert run.merges() == [] and run.main_head() == main, run.merges()
    assert run.github.pull(mq.NUMBER)["state"] != "MERGED"
    state = sup.graph().read_build_state(run.run_id, install_root=run.project.install)
    assert state["merged"] is False
    if case != "closed_elsewhere":  # BO-4600i-1-ii completes that run and names the request
        assert status != "completed", run.why()
    said = step.reasons(run, asked=gate.interaction_id, submitted=submitted)
    assert re.search(CASES[case], said), said
