"""
MODULE: unit_tests/workflows/test_bo_4300g_2_i_flagged_workflows.py
GOAL: Prove the three dispatches BO-4300g-2-i flags in today's deployed workflows no longer send
    workspace-removing power where the caller has not authorised it, by running the real workflows
    under the E2 engine harness and judging the RECORDED dispatches (never the source text):
    quick-fix.js steps guard-checks and ac-creation (and every other step of a full run) go to a
    registered agent that cannot remove a workspace, and finalize-feature.js's cleanup-baseline-worktree clears its scratch copy only in
    the name form (remove --kind scratch --slug "<slug>") the run obtained it with: no location,
    no --force.

Removal capability is judged from config/agent_registry.json at test time, fail closed: an absent
or unregistered agent type, or a permits_shell agent not declaring removal_capable false, counts as
removal-capable (BO-4300g-2).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from _quick_fix_harness import _JS_PATH as _QUICK_FIX_JS  # noqa: E402
from _quick_fix_harness import _full_success_responses, run_workflow_under_e2, shell_step_reply  # noqa: E402
from _workflow_engine_harness import (  # noqa: E402
    catch_up_continue_responses,
    finalize_baseline_responses,
    workspace_ensure_reply,
)

_REPO_ROOT = _THIS_DIR.parent.parent
_FINALIZE_JS = _REPO_ROOT / "templates" / "workflows-js" / "finalize-feature.js"
_REGISTRY = _REPO_ROOT / "config" / "agent_registry.json"
_WS = "/tmp/bo4300g2i-flagged/feature/theta"
_BRANCH = "feature/theta"


def _removal_capable(agent_type: str | None) -> bool:
    """Fail-closed judgement from the registry declaration."""
    if not agent_type:
        return True
    entries = {e["id"]: e for e in json.loads(_REGISTRY.read_text(encoding="utf-8"))["agents"]}
    entry = entries.get(agent_type)
    if entry is None:
        return True
    declared = entry.get("removal_capable")
    if isinstance(declared, bool):
        return declared
    return bool(entry.get("permits_shell"))


def _calls(result: Any, label: str) -> list:
    return [c for c in result.agent_calls if c.label == label]


def _quick_fix_run() -> Any:
    result = run_workflow_under_e2(_QUICK_FIX_JS, timeout=60, label_responses=_full_success_responses())
    assert result.error == "", result.error
    return result


def _finalize_run() -> Any:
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
        "step-7-pr-state": shell_step_reply("MERGED\n"),
        "step-7-unpublished-learnings": shell_step_reply({"case": "completed", "unwritten_records": []}),
        "step-7-clear-workspace": shell_step_reply({"status": "ok", "code": "OK", "verb": "remove",
                                                    "workspace_path": _WS, "removed_path": _WS}),
    }
    result = run_workflow_under_e2(_FINALIZE_JS, timeout=30, label_responses=responses)
    assert result.error == "", result.error
    return result


class TestQuickFixStepsGoToAgentsThatCannotRemove:
    def test_guard_checks_dispatch_goes_to_a_registered_non_removal_agent(self) -> None:
        # covers: BO-4300g-2-i
        # angle: discrimination
        calls = _calls(_quick_fix_run(), "guard-checks")
        assert len(calls) == 1, calls
        agent_type = calls[0].agent_type
        assert agent_type, "a dispatch with no agentType reaches the engine's general agent (every tool)"
        assert not _removal_capable(agent_type), agent_type

    def test_ac_creation_dispatch_goes_to_a_registered_non_removal_agent(self) -> None:
        # covers: BO-4300g-2-i
        # angle: discrimination
        calls = _calls(_quick_fix_run(), "ac-creation")
        assert len(calls) == 1, calls
        agent_type = calls[0].agent_type
        assert agent_type, "a dispatch with no agentType reaches the engine's general agent (every tool)"
        assert not _removal_capable(agent_type), agent_type

    def test_every_dispatch_of_a_full_run_goes_to_a_registered_non_removal_agent(self) -> None:
        # covers: BO-4300g-2-i
        # angle: discrimination
        """No step of a full successful quick-fix run (guards through push-and-pr) reaches the
        engine's general agent or any other removal-capable agent. Wrong version caught: a step
        that still omits agentType, such as baseline-dirty-snapshot, mutation-proof or push-and-pr."""
        calls = _quick_fix_run().agent_calls
        labels = {c.label for c in calls}
        assert {"baseline-dirty-snapshot", "mutation-proof", "push-and-pr"} <= labels, sorted(labels)
        # shell-runner runs exactly the one command it is given (ADR-070); the g-2-i check judges
        # those commands as clearing requests, so they are not judged by agent capability here.
        capable = [(c.label, c.agent_type) for c in calls
                   if c.agent_type != "shell-runner" and _removal_capable(c.agent_type)]
        assert capable == [], capable

    def test_the_judge_fails_closed_on_the_shapes_the_check_flags(self) -> None:
        # covers: BO-4300g-2-i
        # angle: failure
        assert _removal_capable(None)
        assert _removal_capable("not-a-registered-agent")
        assert _removal_capable("worktree-agent")
        assert _removal_capable("shell-runner")  # shell-permitted, declares no removal_capable false yet
        assert not _removal_capable("status-checker")


class TestFinalizeScratchCopyIsClearedByName:
    def test_cleanup_baseline_worktree_sends_the_name_form_and_no_location(self) -> None:
        # covers: BO-4300g-2-i
        # angle: criterion
        result = _finalize_run()
        ensure = _calls(result, "step-0-baseline-workspace")
        cleanup = _calls(result, "cleanup-baseline-worktree")
        assert len(ensure) == 1 and len(cleanup) == 1, [c.label for c in result.agent_calls]
        made = re.search(r'ensure --kind (\w+) --slug ("(?:[^"\\]|\\.)*")', str(ensure[0].prompt))
        assert made, ensure[0].prompt
        kind, slug = made.groups()
        assert kind == "scratch"
        command = str(cleanup[0].prompt)
        assert f"remove --kind {kind} --slug {slug}" in command, command
        assert "--path" not in command, command
        assert "--force" not in command, command
        assert cleanup[0].agent_type == "shell-runner"
        assert not [c for c in result.agent_calls
                    if c.label == "cleanup-baseline-worktree" and _WS in str(c.prompt)]

    def test_cleanup_answer_is_still_recorded_as_scratch_clearing(self) -> None:
        # covers: BO-4300g-2-i
        # angle: seam
        payload = _finalize_run().result
        assert isinstance(payload, dict), payload
        assert payload["scratch_clearing"]["status"] == "ok", payload.get("scratch_clearing")
