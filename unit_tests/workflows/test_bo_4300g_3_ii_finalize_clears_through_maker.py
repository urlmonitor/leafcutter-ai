"""
MODULE: unit_tests/workflows/test_bo_4300g_3_ii_finalize_clears_through_maker.py
GOAL: Prove BO-4300g-3-ii on finalize-feature.js run under the Node-backed E2 engine harness:
    step 7 clears the run's own workspace with ONE workspace-maker `remove --path` command, and
    only after one shell command has read the pull request as MERGED; any other state, an
    unreadable state or a maker refusal keeps the workspace and says why; step 5 never takes the
    workspace off its own branch (a checkout there makes the maker answer NOT_FOUND).

Every assertion is on what the run dispatched and returned, never on the workflow's source text.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

from _workflow_engine_harness import (  # noqa: E402
    catch_up_continue_responses,
    finalize_baseline_responses,
    run_workflow_under_e2,
    shell_step_reply,
    workspace_ensure_reply,
)

_REPO_ROOT = _UNIT_TESTS_DIR.parent
_JS = _REPO_ROOT / "templates" / "workflows-js" / "finalize-feature.js"
_WS = "/tmp/bo4300g3ii-landing/feature/eta"
_BRANCH = "feature/eta"
_PR_STATE = "step-7-pr-state"
_CLEAR = "step-7-clear-workspace"
_OBSERVE = "step-7-unpublished-learnings"
_STAND_IN_DISCARD = "placeholder-discard-value"  # a stand-in value; it must never reach a later prompt


def _maker_removed() -> dict[str, Any]:
    """The maker's ok answer to `remove --path`, as worktree_remove.py prints it."""
    return shell_step_reply({"schema_version": 1, "status": "ok", "code": "OK", "verb": "remove",
                             "workspace_path": _WS, "removed_path": _WS})


def _maker_refused(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return shell_step_reply({"schema_version": 1, "status": "refused", "code": code, "verb": "remove",
                             "message": message, **extra}, exit_status=2)


def _responses(pr_state: Any, clear: Any = None) -> dict[str, Any]:
    responses: dict[str, Any] = {
        "workspace-ensure": workspace_ensure_reply(_WS, branch=_BRANCH),
        "gh-config": {"gh_target_account": None, "gh_repo": None},
        **finalize_baseline_responses(),
        "step-1-pr-probe": {"found": True, "number": 7, "url": "https://example.invalid/pull/7"},
        **catch_up_continue_responses(merge_sha="abc1234"),
        "step-3-test-run": {"passed": True, "output": "ok", "failing_tests": []},
        "step-3.5-closure-probe": {"already_committed": True},
        "pre-step-4-sync-check": {"status": "up_to_date", "local_sha": "def5678", "origin_sha": "def5678"},
        "step-4-pr-state": {"state": "MERGED"},
        "step-5-sync-main": {"head_sha": "def5678", "head_message": "Merge PR #7"},
        "step-6-scope-detect": {"scope": "single-ticket", "tickets_in_scope": [], "tickets_done": [],
                                "tickets_not_done": [], "skipped": False},
        "step-7-worktree-probe": {"exists": True},
        _PR_STATE: pr_state,
        _OBSERVE: shell_step_reply({"case": "completed", "unwritten_records": []}),
    }
    if clear is not None:
        responses[_CLEAR] = clear
    return responses


class _FinalizeRun(unittest.TestCase):
    def run_finalize(self, pr_state: Any, clear: Any = None) -> Any:
        result = run_workflow_under_e2(_JS, timeout=30, label_responses=_responses(pr_state, clear))
        self.assertEqual(result.error, "", result.error)
        self.assertIsInstance(result.result, dict, result.stderr[-2000:])
        return result

    @staticmethod
    def calls(result: Any, label: str) -> list:
        return [c for c in result.agent_calls if c.label == label]

    @staticmethod
    def step7(result: Any) -> list:
        return [c for c in result.agent_calls if c.phase_name == "Step 7"]

    @staticmethod
    def step7_outcomes(payload: dict) -> list:
        return [e for e in payload["step_outcomes"] if str(e.get("step", "")).startswith("Step 7")]


class TestMergedPullRequestClearsThroughOneMakerCommand(_FinalizeRun):
    def test_merged_pr_clears_the_workspace_through_one_maker_remove_command(self) -> None:
        # covers: BO-4300g-3-ii
        # angle: reachability
        result = self.run_finalize(shell_step_reply("MERGED\n"), _maker_removed())
        reads = self.calls(result, _PR_STATE)
        clears = self.calls(result, _CLEAR)
        self.assertEqual((len(reads), len(clears)), (1, 1), [c.label for c in result.agent_calls])
        self.assertLess(reads[0].call_index, clears[0].call_index, "the state is read before any clearing")
        self.assertEqual(reads[0].agent_type, "shell-runner")
        self.assertIn("gh pr view 7 --json state --jq .state", str(reads[0].prompt))

        self.assertEqual(clears[0].agent_type, "shell-runner")
        command = str(clears[0].prompt)
        self.assertIn(f'worktree.py" remove --path "{_WS}"', command)
        for forbidden in ("--discard-token", "--delete-remote-branch", "--force"):
            self.assertNotIn(forbidden, command)
        self.assertEqual([c for c in result.agent_calls if c.agent_type == "worktree-agent"], [],
                         "no free-text removal agent is dispatched")

        payload = result.result
        self.assertEqual(payload["status"], "ok", payload)
        self.assertIs(payload["worktree_removed"], True)
        self.assertEqual(payload["workspace_clearing"]["status"], "removed", payload["workspace_clearing"])
        self.assertEqual(payload["workspace_clearing"]["removed_path"], _WS)
        self.assertIn(7, payload["completed_steps"])
        self.assertEqual(len(self.step7_outcomes(payload)), 1, payload["step_outcomes"])


class TestStateOtherThanMergedKeepsTheWorkspace(_FinalizeRun):
    def test_unmerged_or_unreadable_pr_state_keeps_the_workspace_and_says_why(self) -> None:
        # covers: BO-4300g-3-ii
        # angle: discrimination
        cases = {
            "open": (shell_step_reply("OPEN\n"), "is OPEN, not merged"),
            "closed": (shell_step_reply("CLOSED\n"), "is CLOSED, not merged"),
            "gh failed": (shell_step_reply("", exit_status=1, stderr="HTTP 401"), "could not be read"),
            "prose": ("I checked and it looks merged to me", "could not be read"),
            "other text": (shell_step_reply("merged-ish\n"), "could not be read"),
        }
        for name, (reply, said) in cases.items():
            with self.subTest(name):
                result = self.run_finalize(reply, _maker_removed())
                self.assertEqual(self.calls(result, _CLEAR), [], "no clearing unless MERGED")
                self.assertEqual([c for c in result.agent_calls if c.agent_type == "worktree-agent"], [])
                payload = result.result
                self.assertEqual(payload["status"], "ok", payload)
                self.assertIs(payload["worktree_removed"], False)
                clearing = payload["workspace_clearing"]
                self.assertEqual((clearing["status"], clearing["path"]), ("kept", _WS), clearing)
                self.assertIn(said, clearing["reason"])
                self.assertIn(said, payload["message"])
                self.assertNotIn(7, payload["completed_steps"])
                outcomes = self.step7_outcomes(payload)
                self.assertEqual(len(outcomes), 1, payload["step_outcomes"])
                self.assertIn("Workspace kept", outcomes[0]["outcome"])

    def test_maker_refusal_keeps_the_workspace_and_passes_on_the_code(self) -> None:
        # covers: BO-4300g-3-ii
        # angle: failure
        refusals = {
            "UNSENT_WORK": _maker_refused("UNSENT_WORK", f"{_WS} holds work not on the shared project: 1 unpushed commit(s)",
                                          discard_token=_STAND_IN_DISCARD),
            "PROCESS_HOLDS_FILES": _maker_refused("PROCESS_HOLDS_FILES", "pid 4242 holds files in the workspace"),
            "NOT_FOUND": _maker_refused("NOT_FOUND", "no workspace of this project at that path"),
        }
        for code, reply in refusals.items():
            with self.subTest(code):
                result = self.run_finalize(shell_step_reply("MERGED\n"), reply)
                self.assertEqual(len(self.calls(result, _CLEAR)), 1)
                payload = result.result
                self.assertEqual(payload["status"], "ok", payload)
                self.assertIs(payload["worktree_removed"], False)
                clearing = payload["workspace_clearing"]
                self.assertEqual((clearing["status"], clearing["code"]), ("kept", code), clearing)
                self.assertIn(code, clearing["reason"])
                self.assertEqual(len(self.step7_outcomes(payload)), 1)
                # The one-time discard token is never sent back: exactly one remove request is made.
                self.assertNotIn(_STAND_IN_DISCARD, json.dumps([str(c.prompt) for c in self.step7(result)]))

    def test_an_unusable_maker_reply_is_never_counted_as_cleared(self) -> None:
        # covers: BO-4300g-3-ii
        # angle: failure
        for name, reply in {"prose": "Done, I removed it.", "not json": shell_step_reply("removed\n"),
                            "ok text but exit 2": shell_step_reply({"status": "ok"}, exit_status=2)}.items():
            with self.subTest(name):
                payload = self.run_finalize(shell_step_reply("MERGED\n"), reply).result
                self.assertIs(payload["worktree_removed"], False, payload["workspace_clearing"])
                self.assertEqual(payload["workspace_clearing"]["status"], "kept")


class TestStep5KeepsTheWorkspaceOnItsBranch(_FinalizeRun):
    def test_step_5_never_takes_the_workspace_off_its_branch(self) -> None:
        # covers: BO-4300g-3-ii
        # angle: criterion
        result = self.run_finalize(shell_step_reply("MERGED\n"), _maker_removed())
        syncs = self.calls(result, "step-5-sync-main")
        self.assertEqual(len(syncs), 1)
        prompt = str(syncs[0].prompt)
        self.assertIn(f'git -C "{_WS}" fetch origin', prompt)
        for line in prompt.splitlines():
            if line.strip()[:1].isdigit():
                self.assertNotRegex(line, r"\b(checkout|switch|pull)\b", line)


if __name__ == "__main__":
    unittest.main()
