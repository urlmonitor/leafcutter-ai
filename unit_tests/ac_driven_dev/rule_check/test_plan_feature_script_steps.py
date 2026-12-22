"""
MODULE: test_plan_feature_script_steps (unit_tests/ac_driven_dev/rule_check/)
GOAL: Red-first specification of the follow-up to BO-4300 ticket 18: plan-feature.js sends its
    stage-end script steps (rule-check-<stage>, design-prepass, approval-holds,
    read-covering-ac-titles) to shell-runner as ONE plain command with absolute paths
    (ADR-070), not to worktree-agent, and resolves a relative AC store against the workspace.
ARCHITECTURE: Drives the REAL templates/workflows-js/plan-feature.js through the E2 harness.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "unit_tests"))

from _workflow_engine_harness import run_workflow_under_e2, workspace_ensure_reply  # noqa: E402
from _pause_shell_reply import shell_labels  # noqa: E402

PLAN_FEATURE_JS = REPO_ROOT / "templates" / "workflows-js" / "plan-feature.js"
WORKSPACE = "/tmp/fake-ac-worktree"
SCRIPT_LABELS = ("rule-check-itpo", "design-prepass", "approval-holds", "read-covering-ac-titles")
_SHELL_META = ("&&", ";", "|", "$(", "REPO_ROOT", "`")


def _passed_report() -> str:
    return json.dumps({"verdict": "passed", "location": "x", "records_checked": 1, "findings": [], "records_to_commit": []})


def _both(output: str, exit_code: int = 0) -> dict:
    """A reply carrying both the {output, exit_code} and the shell-runner {stdout, exit_status} shapes."""
    return {"output": output, "exit_code": exit_code, "stderr": "",
            "command": "(scripted)", "stdout": output, "exit_status": exit_code}


def _run_itpo(workspace_reply: dict, check_reply: dict | None = None, route: str = "technical"):
    labels = {
        "workspace-ensure": workspace_reply,
        "stage-0-triage": {"route": route, "existing_acs": ["ACD-1-1"] if route == "covered" else [], "rationale": "forced"},
        "stage-itpo-author": {"status": "ok", "acs_written": ["ACD-9999a-1"], "message": "done"},
        "rule-check-itpo": check_reply if check_reply is not None else _both(_passed_report()),
        "read-covering-ac-titles": _both(json.dumps({"ACD-1-1": "t"})),
        "design-prepass": _both(json.dumps({"records": []})),
        "approval-holds": _both(json.dumps({"held": [], "approved": ["ACD-9999a-1"]})),
        "branch-check": {"output": "ac-authoring/x", "exit_code": 0},
        "commit-stage-output": {"status": "committed", "commit_answer": {"status": "committed", "reason_code": None, "reason": None, "sha": "abc1234"}},
    }
    result = run_workflow_under_e2(PLAN_FEATURE_JS, label_responses=shell_labels(labels), timeout=90)
    assert not result.error, result.error
    return result


def _script_calls(result):
    return [c for c in result.agent_calls if c.label in SCRIPT_LABELS]


def _command_lines(prompt: str) -> list[str]:
    return [ln for ln in str(prompt).splitlines() if ln.strip().startswith("python")]


def test_script_steps_dispatch_to_shell_runner():
    # covers: BO-4300
    # angle: criterion
    """Every script step goes to shell-runner, never worktree-agent; scriptStepAgentId is gone."""
    result = _run_itpo(workspace_ensure_reply(WORKSPACE, ac_store_path=WORKSPACE + "/docs/acceptance-criteria"))
    calls = _script_calls(result)
    labels = {c.label for c in calls}
    assert {"rule-check-itpo", "design-prepass", "approval-holds"} <= labels, labels
    covered = _run_itpo(workspace_ensure_reply(WORKSPACE, ac_store_path=WORKSPACE + "/docs/acceptance-criteria"), route="covered")
    cov_calls = [c for c in covered.agent_calls if c.label == "read-covering-ac-titles"]
    assert cov_calls, [c.label for c in covered.agent_calls]
    for call in calls + cov_calls:
        assert call.agent_type == "shell-runner", (call.label, call.agent_type)
    assert "scriptStepAgentId" not in PLAN_FEATURE_JS.read_text(encoding="utf-8")


def test_script_step_commands_are_single_plain_commands():
    # covers: BO-4300
    # angle: criterion
    """Each script-step prompt carries exactly one python "<abs script>" command line, no shell compounds."""
    result = _run_itpo(workspace_ensure_reply(WORKSPACE, ac_store_path=WORKSPACE + "/docs/acceptance-criteria"))
    covered = _run_itpo(workspace_ensure_reply(WORKSPACE, ac_store_path=WORKSPACE + "/docs/acceptance-criteria"), route="covered")
    calls = _script_calls(result) + [c for c in covered.agent_calls if c.label == "read-covering-ac-titles"]
    assert len(calls) >= 4, [c.label for c in calls]
    for call in calls:
        lines = _command_lines(call.prompt)
        assert len(lines) == 1, (call.label, call.prompt)
        cmd = lines[0].strip()
        assert re.match(r'^python(3)? (-c )?', cmd), cmd
        if call.label != "read-covering-ac-titles":
            assert re.match(r'^python "(/|[A-Za-z]:[\\/])[^"]+\.py" ', cmd), (call.label, cmd)
        for token in _SHELL_META:
            body = cmd.split("-c ", 1)[0] if call.label == "read-covering-ac-titles" else cmd
            assert token not in body, (call.label, token, cmd)


def test_relative_store_root_resolved_against_workspace():
    # covers: BO-4300
    # angle: failure
    """With no ac_store_path in the workspace answer, --store-root is absolute under the workspace."""
    result = _run_itpo(workspace_ensure_reply(WORKSPACE))
    check = next(c for c in result.agent_calls if c.label == "rule-check-itpo")
    assert f'--store-root "{WORKSPACE}/docs/acceptance-criteria"' in check.prompt, check.prompt
    for call in _script_calls(result):
        assert not re.search(r'(?<![/\w])docs/acceptance-criteria', call.prompt.replace(WORKSPACE + "/docs/acceptance-criteria", "")), (call.label, call.prompt)


def test_rule_check_still_fails_closed_on_unreadable_reply():
    # covers: BO-4300
    # angle: failure
    """An empty or refused shell-runner reply keeps the stage uncommitted and the run not ok."""
    for reply in ({"command": "x", "exit_status": 0, "stdout": "", "stderr": ""},
                  {"declined": True, "reason": "refused"}):
        result = _run_itpo(workspace_ensure_reply(WORKSPACE, ac_store_path=WORKSPACE + "/docs/acceptance-criteria"), reply)
        labels = [c.label for c in result.agent_calls]
        rc = next((c for c in result.agent_calls if c.label == "rule-check-itpo"), None)
        assert rc is not None and rc.agent_type == "shell-runner", labels
        assert "commit-stage-output" not in labels, labels
        assert "design-prepass" not in labels, labels
        assert (result.result or {}).get("status") != "ok", result.result
