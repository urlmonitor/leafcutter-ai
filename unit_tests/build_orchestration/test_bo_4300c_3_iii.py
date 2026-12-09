"""
MODULE: unit_tests/build_orchestration/test_bo_4300c_3_iii.py
AC: BO-4300c-3-iii -- "A ready answer is accepted even when the executor relays the maker's own
    messages with it".
GOAL: Prove on the DEPLOYED workflows (the build fills the WORKSPACE-ANSWER block from its single
    source) that
    - a shell-executor reply whose stdout holds the maker's own stderr lines (git's `fatal: not a
      git repository`, clone progress) merged around the one JSON answer line is ACCEPTED;
    - the maker command keeps the maker's stderr out of what is parsed by sending it to a log file
      inside the project's git directory, and a rejection names that log;
    - build-feature.js, run under the workflow harness with such a merged reply, goes past its
      workspace step instead of refusing it.
BUSINESS CONTEXT: 2026-12-09, DIAGraph consumer, twice: /build-feature refused "no valid answer was
    received from the workspace maker (its output is not one JSON object)" although the maker had
    succeeded. The executor's shell tool merges stdout and stderr; workspaceAcceptAnswer parsed the
    whole text, while parseStepJson (TQ-500f-3-v) in the same block already reads "the one line that
    is, on its own, a JSON object" for exactly this case.
ARCHITECTURE: The block is cut out of the deployed build-feature.js and evaluated with node and no
    workflow engine (as unit_tests/_shared/_bo4500b3_support.py does for COMMIT-ANSWER); the
    behavioural run uses the shared BO-4300c-3 harness fixtures.
"""
from __future__ import annotations

import json
import subprocess
import unittest
from typing import Any

from unit_tests.build_orchestration._bo_4300c_3_fixtures import (
    END_MARKER,
    GIVEN_WORKSPACE,
    START_MARKER,
    deployed_workflows_dir,
    ok_maker_answer,
    run_scenario,
    shell_result,
    terminal_text,
    workspace_calls,
)

ROOT = "/abs/project"
LOG = ROOT + "/.git/leafcutter-workspace-maker.log"
MAKER = ROOT + "/.leafcutter/scripts/worktree.py"
NOISE = (
    "fatal: not a git repository (or any of the parent directories): .git\n"
    "Cloning into '/abs/project-worktrees/ticket/x'...\n"
    "done.\n"
    "Switched to a new branch 'ticket/x'\n"
)

_NODE_DRIVER = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const a = input.text.indexOf(input.start), b = input.text.indexOf(input.end);
const block = input.text.slice(a + input.start.length, b);
const api = new Function('var args = {}; var agent = null;\n' + block +
  '\n;return {workspaceAcceptAnswer, makerCommand, makerLocation, workspaceVerifyCommand};')();
const out = {};
for (const [name, fn, argv] of input.calls.map((c) => [c.name, api[c.fn], c.args])) {
  try { out[name] = fn(...argv); } catch (e) { out[name] = {raised: String(e && e.message || e)}; }
}
process.stdout.write(JSON.stringify(out));
"""


def _evaluate(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the deployed block's functions under node; returns {call name: result}."""
    text = (deployed_workflows_dir() / "build-feature.js").read_text(encoding="utf-8")
    payload = json.dumps({"text": text, "start": START_MARKER, "end": END_MARKER, "calls": calls})
    try:
        done = subprocess.run(["node", "-e", _NODE_DRIVER], input=payload, capture_output=True,
                              text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"node could not evaluate the WORKSPACE-ANSWER block: {exc} {getattr(exc, 'stderr', '')}"
        raise AssertionError(msg) from exc
    return json.loads(done.stdout)


def _reply(stdout: str, exit_status: int = 0) -> dict[str, Any]:
    reply = shell_result(stdout, exit_status)
    reply["command"] = f'python3 "{MAKER}" ensure --kind ticket --slug "x" 2>>"{LOG}"'
    return reply


class ReadyAnswerAmongMakerMessages(unittest.TestCase):
    """BO-4300c-3-iii, block level (node, no engine)."""

    def test_ready_answer_is_accepted_when_executor_relays_maker_stderr_with_it(self):
        # covers: BO-4300c-3-iii
        merged = NOISE + json.dumps(ok_maker_answer()) + "\nexit: 0\n"
        out = _evaluate([{"name": "r", "fn": "workspaceAcceptAnswer", "args": [_reply(merged)]}])["r"]
        self.assertTrue(out.get("accepted"), f"a ready answer among the maker's messages was refused: {out}")
        self.assertEqual(out.get("workspace_path"), GIVEN_WORKSPACE)

    def test_two_different_json_lines_are_still_no_answer(self):
        other = dict(ok_maker_answer(), workspace_path="/elsewhere")
        merged = json.dumps(ok_maker_answer()) + "\n" + json.dumps(other) + "\n"
        out = _evaluate([{"name": "r", "fn": "workspaceAcceptAnswer", "args": [_reply(merged)]}])["r"]
        self.assertFalse(out.get("accepted"), "two different answers must never be picked between")

    def test_maker_command_sends_maker_stderr_to_a_log_in_the_git_directory(self):
        out = _evaluate([
            {"name": "loc", "fn": "makerLocation", "args": [ROOT, ".leafcutter"]},
            {"name": "cmd", "fn": "makerCommand",
             "args": [{"ok": True, "root": ROOT, "path": MAKER, "log": LOG}, "ensure", {"kind": "ticket", "slug": "x"}]},
        ])
        self.assertEqual(out["loc"].get("log"), LOG, out["loc"])
        self.assertEqual(out["cmd"], f'python3 "{MAKER}" ensure --kind ticket --slug "x" 2>>"{LOG}"')

    def test_verify_command_derived_from_ensure_keeps_the_log_redirect(self):
        ensure = f'python3 "{MAKER}" ensure 2>>"{LOG}"'
        out = _evaluate([{"name": "v", "fn": "workspaceVerifyCommand", "args": [ensure, "/abs/ws"]}])["v"]
        self.assertEqual(out, f'python3 "{MAKER}" verify --path "/abs/ws" 2>>"{LOG}"')

    def test_a_refusal_names_the_log_holding_the_makers_stderr(self):
        refused = json.dumps({"status": "refused", "code": "OCCUPIED", "message": "occupied"})
        out = _evaluate([{"name": "r", "fn": "workspaceAcceptAnswer", "args": [_reply(refused, 2)]}])["r"]
        self.assertFalse(out.get("accepted"))
        self.assertIn(LOG, out.get("reason", ""), f"the refusal must cite the stderr log: {out}")


class BuildFeatureGoesPastAMergedReadyAnswer(unittest.TestCase):
    """BO-4300c-3-iii, behavioural: the deployed build-feature.js under the harness."""

    def test_build_feature_accepts_a_ready_answer_relayed_with_maker_messages(self):
        merged = shell_result(NOISE + json.dumps(ok_maker_answer()) + "\n")
        result = run_scenario("build-feature.js", merged)
        calls = workspace_calls(result)
        self.assertEqual(len(calls), 1, "exactly one workspace dispatch")
        self.assertNotIn("Workspace step failed", terminal_text(result))
        self.assertIn(' 2>>"', str(calls[0].prompt), "the maker command must send its stderr to a log")


if __name__ == "__main__":
    unittest.main()
