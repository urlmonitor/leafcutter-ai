"""
MODULE: test_acd_1300e_3_i
GOAL: Behavioural tests for ACD-1300e-3-i -- every pause of the same kind persists, not just some of them: five
    headless runs reaching the same gate each end paused_awaiting_input with their record on disk, from a project
    root and from a linked worktree, and an unwritable store is reported as a failed store write.
Red until plan-feature.js sends the pause steps to the one fixed executor (shell-runner) as one plain command whose
store is derived from args.workspace, and reports the failed write's own output.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402
from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout  # noqa: E402  (the one sanctioned spelling of a linked checkout)

_RUN_IDS = [f"acd1300e3i-run-{n}" for n in range(1, 6)]


def _headless(ws, run_id, **over):
    return s.go(ws, s.pause_table(**over), {"run_id": run_id})


def _persist_for_real(result, cwd):
    persist = s.of(result, "pause-persist")
    assert len(persist) == 1, [c.label for c in result.agent_calls]
    return s.run_for_real(s.command_of(persist[0]), cwd=cwd)


class TestFiveRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.results = {rid: _headless(cls.ws, rid) for rid in _RUN_IDS}
        cls.procs = {rid: _persist_for_real(r, cls.ws.path.parent) for rid, r in cls.results.items()}

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_five_headless_runs_all_reported_waiting_with_records(self):
        # covers: ACD-1300e-3-i
        # angle: real_artifact
        """Five run ids reaching the same gate each return paused_awaiting_input; the pause-persist command captured
        for each run, run for real, leaves paused_runs/<run_id>.json on disk for each of the five."""
        for rid, result in self.results.items():
            self.assertEqual(s.terminal(result)["status"], "paused_awaiting_input", rid)
            self.assertEqual(self.procs[rid].returncode, 0, self.procs[rid].stderr.decode("utf-8", "replace"))
        on_disk = sorted(p.name for p in self.ws.store.glob("*.json")) if self.ws.store.is_dir() else []
        self.assertEqual(on_disk, sorted(f"{rid}.json" for rid in _RUN_IDS))

    def test_none_of_five_runs_ends_pause_persist_failed(self):
        # covers: ACD-1300e-3-i
        # angle: discrimination
        """No result is pause_persist_failed and the agentType is the identical shell-runner for every pause-record
        dispatch of every run. Wrong versions caught: executor chosen from a list or by fallback so different runs hit
        different agents; the fix reverted."""
        types = set()
        for rid, result in self.results.items():
            self.assertNotEqual(s.terminal(result)["status"], "pause_persist_failed", rid)
            self.assertTrue(s.store_calls(result), rid)
            types |= {c.agent_type for c in s.store_calls(result)}
        self.assertEqual(types, {s.EXECUTOR})

    def test_five_runs_reachable_from_workflow_entry(self):
        # covers: ACD-1300e-3-i
        # angle: reachability
        """Each of the five runs started through the E2 harness on plan-feature.js ends with the terminal payload for
        its own run id and gate, after pause-persist and its read-back, both on shell-runner."""
        for rid, result in self.results.items():
            out = s.terminal(result)
            self.assertEqual((out["status"], out["run_id"], out["gate_id"]), ("paused_awaiting_input", rid, s.GATE))
            self.assertEqual([c.agent_type for c in s.of(result, "pause-persist") + s.of(result, "pause-persist-verify")],
                             [s.EXECUTOR, s.EXECUTOR])


class TestWorktreeAndFailure(unittest.TestCase):
    def test_five_runs_from_worktree_persist_to_shared_store(self):
        # covers: ACD-1300e-3-i
        # angle: boundary
        """With the process started in a linked git worktree of a temporary project, the runs' commands name the store
        derived from args.workspace's workspace_path, not the working directory, and the records land in that store and
        are readable from the project root."""
        ws = s.Workspace()
        tmp = tempfile.TemporaryDirectory(prefix="acd1300e3i-proj-")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(ws.cleanup)
        project = Path(tmp.name).resolve() / "project"
        linked = Path(tmp.name).resolve() / "linked"
        git = lambda *a, cwd=project: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
        project.mkdir()
        git("init", "-q")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
        link_checkout(project, [str(linked)])
        before = Path.cwd()
        os.chdir(linked)
        self.addCleanup(os.chdir, before)
        ids = _RUN_IDS[:5]
        results = {rid: _headless(ws, rid) for rid in ids}
        for rid, result in results.items():
            self.assertEqual(s.terminal(result)["status"], "paused_awaiting_input", rid)
            cmd = s.command_of(s.of(result, "pause-persist")[0])
            self.assertIn(f'--store-dir "{ws.store_posix}"', cmd)
            self.assertNotIn(linked.as_posix(), cmd)
            proc = s.run_for_real(cmd, cwd=linked)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertEqual(sorted(p.name for p in ws.store.glob("*.json")), sorted(f"{r}.json" for r in ids))
        read = s.command_of(s.of(results[ids[0]], "pause-persist-verify")[0])
        proc = s.run_for_real(read, cwd=project)
        self.assertTrue(__import__("json").loads(proc.stdout.decode("utf-8"))["exists"])

    def test_unwritable_store_reports_store_write_cause_and_keeps_drafts(self):
        # covers: ACD-1300e-3-i
        # angle: failure
        """With the store location blocked by a regular file, the real pause_store.py exits non-zero and the scripted
        result carries its exit_status and stderr; the run returns pause_persist_failed, its message names the store
        write (not a refusal by the executor), and the drafted AC files are byte-identical."""
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        draft = ws.path / "docs" / "acceptance-criteria" / "x" / "ACD-9401.yaml"
        draft.parent.mkdir(parents=True)
        draft.write_bytes("id: ACD-9401\ntitle: drafted\n".encode("utf-8"))
        digest = hashlib.sha256(draft.read_bytes()).hexdigest()
        ws.store.write_text("a regular file where the store directory should be", encoding="utf-8")
        first = _headless(ws, "acd1300e3i-blocked")
        proc = _persist_for_real(first, ws.path.parent)
        self.assertNotEqual(proc.returncode, 0, "the blocked store must make the real write fail")
        written = s.as_reply(proc)
        second = _headless(ws, "acd1300e3i-blocked", **{"pause-persist": written, "pause-persist-verify": s.ABSENT})
        out = s.terminal(second)
        self.assertEqual(out["status"], "pause_persist_failed", out)
        message = out["message"].lower()
        self.assertIn(written["stderr"].strip().splitlines()[-1].lower(), message, "the write's own error output is quoted")
        self.assertIn("store", message)
        self.assertIn("write", message)
        for refusal in ("declin", "refus", "outside its role", "not permitted"):
            self.assertNotIn(refusal, message)
        self.assertEqual(hashlib.sha256(draft.read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
