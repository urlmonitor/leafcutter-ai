"""
MODULE: test_fin_100g_5_finalize_finds_existing_workspace
GOAL: /finalize-feature <branch-or-name> run without a handed-in workspace must FIND the work's own existing
    workspace with ONE read-only maker `locate`, and must never ask the maker to `ensure` (create) one
    (FIN-100g-5).

Drives the REAL templates/workflows-js/finalize-feature.js through the E2 harness. The locate step keeps the
existing `workspace-ensure` dispatch label and the maker's ok answer shape, so it is scripted with the
harness's own reply builders; a refusal is the maker's real refused answer with exit status 2.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_UNIT_TESTS = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS))

from _workflow_engine_harness import (  # noqa: E402
    finalize_baseline_responses,
    run_workflow_under_e2,
    shell_step_reply,
    workspace_ensure_reply,
)

FINALIZE_JS = _UNIT_TESTS.parent / "templates" / "workflows-js" / "finalize-feature.js"
STEP_LABEL = "workspace-ensure"
MINE = "/tmp/ws-fin100g5/my-work"


def _run(arg: str, reply: dict):
    responses = {**finalize_baseline_responses(), STEP_LABEL: reply}
    result = run_workflow_under_e2(FINALIZE_JS, timeout=60, label_responses=responses, args={"target": arg})
    assert result.error == "", f"harness error: {result.error}"
    return result


def _prompt(call) -> str:
    return call.prompt if isinstance(call.prompt, str) else json.dumps(call.prompt)


def _maker_steps(result) -> list:
    return [c for c in result.agent_calls if c.label == STEP_LABEL]


def _ensures(result) -> list:
    """Every maker ensure of the WORK's workspace; Step 0's throwaway baseline copy (kind scratch) is not one."""
    return [c for c in result.agent_calls
            if "worktree.py" in _prompt(c) and " ensure" in _prompt(c) and "--kind scratch" not in _prompt(c)]


def _payload(result) -> dict:
    return result.result if isinstance(result.result, dict) else {}


def test_fin_100g_5_bare_argument_locates_the_feature_workspace_without_ensure():
    # covers: FIN-100g-5
    # angle: criterion
    """A bare argument: ONE locate for the feature slug, no ensure, and the run works in the located workspace."""
    result = _run("my-work", workspace_ensure_reply(MINE, branch="feature/my-work"))

    steps = _maker_steps(result)
    assert len(steps) == 1, "exactly one maker step must be dispatched for the workspace"
    prompt = _prompt(steps[0])
    assert " locate --kind feature --slug " in prompt and '"my-work"' in prompt, prompt
    assert _ensures(result) == [], "finalize must never ask the maker to ensure a workspace"
    later = [c for c in result.agent_calls if c.call_index > steps[0].call_index]
    assert later and any(MINE in _prompt(c) for c in later), "the run must go on in the located workspace"
    assert "/tmp/harness-default-workspace" not in json.dumps([_prompt(c) for c in result.agent_calls])


def test_fin_100g_5_kind_prefixed_argument_locates_that_kind():
    # covers: FIN-100g-5
    # angle: boundary
    """'<kind>/<slug>' locates that kind with the bare slug; 'feature/<slug>' is not slugged to 'feature-<slug>'."""
    for arg, kind, slug in (("epic/big-thing", "epic", "big-thing"), ("feature/my-work", "feature", "my-work")):
        result = _run(arg, workspace_ensure_reply(MINE, branch=arg))
        steps = _maker_steps(result)
        assert len(steps) == 1, arg
        prompt = _prompt(steps[0])
        assert f" locate --kind {kind} --slug " in prompt and f'"{slug}"' in prompt, (arg, prompt)
        assert _ensures(result) == [], arg


def test_fin_100g_5_not_found_stops_with_error_naming_the_argument():
    # covers: FIN-100g-5
    # angle: failure
    """Negative control: the maker's NOT_FOUND ends the run with an error naming the argument; nothing else runs."""
    refusal = {"status": "refused", "code": "NOT_FOUND",
               "message": "No workspace marker found at /tmp/ws-fin100g5/feature/no-such-work."}
    result = _run("no-such-work", shell_step_reply(refusal, exit_status=2, command="worktree.py locate (test)"))

    payload = _payload(result)
    assert payload.get("status") == "error", payload
    message = str(payload.get("message"))
    assert "no-such-work" in message and "NOT_FOUND" in message, message
    assert _ensures(result) == [], "an unfound workspace must not fall back to creating one"
    steps = _maker_steps(result)
    assert len(steps) == 1
    assert [c.label for c in result.agent_calls if c.call_index > steps[0].call_index] == [], \
        "no step may run after the refused locate"
