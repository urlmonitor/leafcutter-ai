"""
Behavioral test: a resumed `edit` answer carries the user's feedback to the re-dispatched author.

Split out of test_bo_2300_pause_resume.py (ACD-1300e-3) so that file stays within its size
ratchet; the test function is moved unchanged and shares that module's helpers.
"""

from __future__ import annotations

import sys
from pathlib import Path

# unit_tests/ must be on sys.path so the harness and sibling modules import from here.
_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

from _pause_shell_reply import pause_reply  # noqa: E402
from _workflow_engine_harness import run_workflow_under_e2  # noqa: E402
from workflows.test_bo_2300_pause_resume import _PLAN_FEATURE_JS, _TIMEOUT, _with_workspace_permission  # noqa: E402


def test_edit_answer_preserves_feedback_through_resume():
    """A resumed `edit` must carry the user's feedback to the re-dispatched author.

    applyAnswerByType dropped `feedback`, so the mid-pipeline gate read undefined
    and re-ran the author with an EMPTY feedback string — consuming the single
    permitted retry and then aborting uncommitted. The user's words must reach the
    author prompt.
    """
    feedback_text = "ADD-A-PER-RUN-WORKSPACE-IDENTITY-CRITERION"
    result = run_workflow_under_e2(
        _PLAN_FEATURE_JS,
        timeout=_TIMEOUT,
        label_responses=_with_workspace_permission({
            "read-pause-record": pause_reply({"exists": True, "stale": False}),
            # Force the behavioral route so the BA stage — and therefore gate-ba —
            # is actually reached. Without this the harness routes to `technical`,
            # which skips straight to the IT-PO stage and gate-ba never occurs.
            "stage-0-triage": {
                "route": "behavioral",
                "existing_acs": [],
                "parent_l1_id": "BO-1500a",
                "rationale": "test fixture — force the BA stage",
            },
        }),
        args={
            "run_id": "test-bo2300-edit-feedback",
            "resume_answer": {
                "gate_id": "gate-ba",
                "type": "single_choice",
                "action": "edit",
                "feedback": feedback_text,
                "channel": "person",
            },
        },
    )
    assert result.error == "", f"Harness error: {result.error}"

    # The feedback must appear in SOME dispatched author prompt — proving it was
    # consumed in control flow rather than merely accepted and discarded.
    carrying = [
        c.label for c in result.agent_calls
        if isinstance(c.prompt, str) and feedback_text in c.prompt
    ]
    assert carrying, (
        "The edit feedback never reached any dispatched prompt — applyAnswerByType "
        "is dropping it again. Dispatched labels: "
        f"{[c.label for c in result.agent_calls]}"
    )
