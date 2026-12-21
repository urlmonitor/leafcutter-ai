"""
MODULE: test_acd_1300e_3_ii
GOAL: Behavioural tests for ACD-1300e-3-ii -- each pause-record step is ONE plain command given to the agent whose
    only job is to run one command (shell-runner): one pause_store.py invocation with absolute double-quoted script
    and store paths derived from the accepted workspace_path; no cd, &&, ||, ;, pipe, $(...), backtick, VAR= prefix
    or line break; the step's result is read from the relayed reply's stdout only.
Red until plan-feature.js builds that command (one builder, one dispatch-and-classify path) for every pause step.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402
from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout  # noqa: E402  (the one sanctioned spelling of a linked checkout)


def _would_decline(cmd: str) -> bool:
    """The one-command executor's charter (ADR-070 1.3): a compound or nested command line is declined."""
    return any(re.search(pat, cmd) for pat, _ in s._FORBIDDEN)  # noqa: SLF001


class TestPlainCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.hop1 = s.go(cls.ws, s.pause_table())
        cls.hop2 = s.go(cls.ws, s.resume_table(s.pause_record(), **s.ORPHANS), s.approve())

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def _calls(self):
        return s.store_calls(self.hop1) + s.store_calls(self.hop2)

    def test_every_pause_store_command_is_one_plain_absolute_command(self):
        # covers: ACD-1300e-3-ii
        # angle: discrimination
        """For every pause-store dispatch of a pause and a resume, the prompt names one pause_store.py invocation with
        absolute double-quoted script and store paths and none of cd, &&, ||, ;, pipe, $(...), backtick, VAR= prefix or
        line break. Wrong versions caught: the compound line kept with only the agent switched; a script path relative
        to the working directory."""
        calls = self._calls()
        self.assertGreaterEqual(len(calls), 6)
        bad = {}
        for c in calls:
            lines = s.command_lines(c)
            bad[str(c.label)] = ["lines=%d" % len(lines)] if len(lines) != 1 else s.plain_violations(lines[0], self.ws)
        self.assertEqual({k: v for k, v in bad.items() if v}, {})

    def test_pause_store_requests_go_to_shell_runner_only(self):
        # covers: ACD-1300e-3-ii
        # angle: discrimination
        """Every pause-store dispatch has agentType shell-runner (none worktree-agent, status-checker or
        command-step-runner) and its prompt holds only the command and the run-unchanged instruction."""
        calls = self._calls()
        self.assertTrue(calls)
        self.assertEqual({c.agent_type for c in calls}, {s.EXECUTOR})
        for c in calls:
            prompt = str(c.prompt)
            self.assertIn("unchanged", prompt, c.label)
            for extra in ("Interactive gate", "Persist this", "Confirm a pause", "Read the durable", "Clear its durable",
                          "REPO_ROOT", "pending-question"):
                self.assertNotIn(extra, prompt, f"{c.label}: request carries more than the command")

    def test_step_result_is_read_from_the_relayed_stdout(self):
        # covers: ACD-1300e-3-ii
        # angle: seam
        """The pause-store JSON a step acts on is parsed from the stdout string of a {command, exit_status, stdout,
        stderr} reply; a reply carrying the same JSON in another field is not accepted as the record."""
        record = s.pause_record()
        elsewhere = {"command": "x", "exit_status": 0, "stdout": "", "stderr": "",
                     "record": record, "exists": True, "stale": False}
        table = s.resume_table(record, **{k: elsewhere for k in (
            "peek-pause-record", "read-pause-record", "peek-pause-record-retry-1", "peek-pause-record-retry-2",
            "read-pause-record-retry-1", "read-pause-record-retry-2")})
        rejected = s.go(self.ws, table, s.approve())
        self.assertNotIn("commit-stage-output", s.names(rejected), "an answer was applied from a record not in stdout")
        self.assertNotIn("clear-pause-record", s.names(rejected))
        accepted = self.hop2
        self.assertIn("clear-pause-record", s.names(accepted), accepted.result)
        self.assertIn("commit-stage-output", s.names(accepted))

    def test_leftover_record_scan_follows_the_same_two_rules(self):
        # covers: ACD-1300e-3-ii
        # angle: criterion
        """A resume whose orphan scan lists a candidate dispatches orphan-scan-pause-record with a single plain
        command to shell-runner."""
        scans = s.of(self.hop2, "orphan-scan-pause-record")
        self.assertTrue(scans, s.names(self.hop2))
        self.assertEqual({c.agent_type for c in scans}, {s.EXECUTOR})
        self.assertEqual(s.plain_violations(s.command_of(scans[0]), self.ws), [])

    def test_pause_and_resume_use_the_maker_workspace_store(self):
        # covers: ACD-1300e-3-ii
        # angle: real_artifact
        """The pause-persist command captured from a run with args.workspace at a temporary directory (holding a copy
        of the installed pause_store.py) writes <workspace_path>/.leafcutter/paused_runs/<run_id>.json when run for
        real; the captured read command returns that record; a resume fed that real stdout applies the answer."""
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        first = s.go(ws, s.pause_table())
        write = s.run_for_real(s.command_of(s.of(first, "pause-persist")[0]), cwd=ws.path.parent)
        self.assertEqual(write.returncode, 0, write.stderr.decode("utf-8", "replace"))
        self.assertTrue(ws.record_file().is_file())
        probe = s.go(ws, s.resume_table(s.pause_record()), s.approve())
        read = s.run_for_real(s.command_of(s.of(probe, "peek-pause-record")[0]), cwd=ws.path.parent)
        self.assertEqual(read.returncode, 0, read.stderr.decode("utf-8", "replace"))
        reply = s.as_reply(read)
        self.assertIn('"exists": true', reply["stdout"])
        resumed = s.go(ws, s.resume_table(None, **{"peek-pause-record": reply, "read-pause-record": reply}), s.approve())
        self.assertIn("commit-stage-output", s.names(resumed), resumed.result)
        self.assertIn("clear-pause-record", s.names(resumed))

    def test_run_started_from_linked_worktree_uses_the_project_store(self):
        # covers: ACD-1300e-3-ii
        # angle: boundary
        """Run once with the process in the project root and once in a linked git worktree: both build identical
        pause-store commands (the store comes from workspace_path), and running them writes to and reads from the
        project's own store."""
        ws = s.Workspace()
        tmp = tempfile.TemporaryDirectory(prefix="acd1300e3ii-proj-")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(ws.cleanup)
        root = Path(tmp.name).resolve()
        project, linked = root / "project", root / "linked"
        project.mkdir()
        git = lambda *a: subprocess.run(["git", *a], cwd=project, check=True, capture_output=True)  # noqa: E731
        git("init", "-q")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
        link_checkout(project, [str(linked)])
        before = Path.cwd()
        self.addCleanup(os.chdir, before)
        cmds = {}
        for where in (project, linked):
            os.chdir(where)
            result = s.go(ws, s.pause_table())
            cmds[where.name] = [s.command_lines(c) for c in s.store_calls(result)]
        self.assertTrue(cmds["project"])
        self.assertEqual(cmds["project"], cmds["linked"])
        for lines in cmds["linked"]:
            self.assertEqual(len(lines), 1)
            self.assertIn(f'--store-dir "{ws.store_posix}"', lines[0])
        proc = s.run_for_real(cmds["linked"][0][0], cwd=linked)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertTrue(ws.record_file().is_file())

    def test_finalize_gate_child_1_compound_line_decline_does_not_recur(self):
        # covers: ACD-1300e-3-ii
        # angle: discrimination
        """The 2026-10-25 shape: an executor that declines any command containing cd, &&, ||, ;, |, $( or a backtick
        and runs plain ones. Every pause-store command the run builds is checked against that rule and declined
        accordingly; the gate-ba pause must still end paused_awaiting_input with no decline reaching
        pause_persist_failed. Wrong version caught: the compound line kept with only the agent switched."""
        probe = s.go(self.ws, s.pause_table())
        declines = {str(c.label): s.declined("compound command: not one plain command", s.EXECUTOR)
                    for c in s.store_calls(probe) if _would_decline(" ".join(s.command_lines(c)))}
        self.assertEqual(declines, {}, "the pause-store command is compound; the one-command executor declines it")
        result = s.go(self.ws, s.pause_table(**declines))
        self.assertEqual(s.terminal(result)["status"], "paused_awaiting_input")

    def test_pause_store_steps_reachable_from_the_workflow_entry(self):
        # covers: ACD-1300e-3-ii
        # angle: reachability
        """plan-feature.js started through the E2 harness at the business-analyst decision point with no person
        attached dispatches pause-persist and pause-persist-verify as shell-runner commands and returns
        paused_awaiting_input for gate-ba."""
        out = s.terminal(self.hop1)
        self.assertEqual((out["status"], out["gate_id"]), ("paused_awaiting_input", "gate-ba"))
        for base in ("pause-persist", "pause-persist-verify"):
            calls = s.of(self.hop1, base)
            self.assertEqual([c.agent_type for c in calls], [s.EXECUTOR], base)
            self.assertEqual(s.plain_violations(s.command_of(calls[0]), self.ws), [])


if __name__ == "__main__":
    unittest.main()
