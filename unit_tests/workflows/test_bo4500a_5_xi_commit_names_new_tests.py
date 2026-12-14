"""
MODULE: unit_tests/workflows/test_bo4500a_5_xi_commit_names_new_tests.py
GOAL: BO-4500a-5-xi -- the build routes' commit dispatch names the test files the ticket's
      test-writer wrote, in templates/workflows-js/build-feature.js and its twin build-ticket.js.
BUSINESS CONTEXT: DIAGraph ticket 03_TICKET-20261201-EXP-200a-1: the test-writer created
      site/components/ui/__tests__/test_exp_200a_1.spec.tsx. A new file is untracked, so it is
      neither staged nor in files_touched, and the commit agent (which commits exactly the files
      the dispatch names plus what is staged) left it out of the commit.
The TEMPLATES run under the E2 harness; assertions are on the recorded commit dispatch prompt.
"""

from __future__ import annotations

import sys
from pathlib import Path

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

import workflows._tq500g1vi_fixtures as fx  # noqa: E402

NEW_TEST = "site/components/ui/__tests__/test_exp_200a_1.spec.tsx"
EARLIER_TEST = "site/components/ui/__tests__/test_earlier.spec.tsx"


def _commit_prompt(result) -> str:
    commits = fx.calls(result, fx.COMMIT)
    assert len(commits) == 1, f"expected one commit dispatch, recorded labels: {fx.labels_of(result)}"
    return commits[0].prompt


def test_commit_dispatch_names_the_test_files_test_writer_wrote():
    # covers: BO-4500a-5-xi
    # angle: criterion
    # must_catch: the commit dispatch names only files_touched, so a new untracked test file is never committed
    for route in fx.ROUTES:
        writer = {"status": "ok", "message": "wrote tests", "tests_written": [NEW_TEST], "red_baseline_verified": True}
        result = fx.run_route(route, {"test-writer": writer}, phases=("test-writer", "pr-reviewer", "commit"))
        prompt = _commit_prompt(result)
        assert NEW_TEST in prompt, f"{route.key}: the commit dispatch does not name {NEW_TEST}: {prompt[:600]}"
        reviewer = fx.calls(result, fx.REVIEWER)[0].prompt
        assert NEW_TEST not in reviewer, f"{route.key}: the test-file note leaked into another phase's dispatch"


def test_resumed_drive_names_the_test_files_an_earlier_drive_wrote():
    # covers: BO-4500a-5-xi
    # angle: boundary
    # must_catch: a resumed drive whose test-writer is already signed off names no test file
    for route in fx.ROUTES:
        planner = fx.planner_reply(fx.WT, fx.DEFAULT_PHASES, (fx.AC,))
        planner["existing_test_files"] = [EARLIER_TEST]
        result = fx.run_route(route, {fx.PLANNER: planner})
        assert EARLIER_TEST in _commit_prompt(result), f"{route.key}: resumed drive's commit dispatch omits {EARLIER_TEST}"


def test_no_test_files_leaves_the_commit_list_as_files_touched():
    # covers: BO-4500a-5-xi
    # angle: discrimination
    for route in fx.ROUTES:
        prompt = _commit_prompt(fx.run_route(route))
        assert 'Files touched: ["scripts/stub_impl.py"].' in prompt, f"{route.key}: commit list changed: {prompt[:400]}"
