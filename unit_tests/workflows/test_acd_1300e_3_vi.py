"""
MODULE: test_acd_1300e_3_vi
GOAL: Behavioural tests for ACD-1300e-3-vi -- a declined clearing of a pause record is stated in the run's result, not
    only in a log line. A run resumed past gate-ba whose clear-pause-record step is declined (or fails, or whose
    clear-pause-record-verify read-back still finds the record) continues exactly as after a confirmed clear, but its
    terminal result states that the record was NOT cleared: the clear step and the declining agent, the stated reason,
    the record's location <workspace_path>/.leafcutter/paused_runs/<run_id>.json, that it still names the gate the run
    has passed and can be deleted once nothing is waiting on the run. Nothing reports the record as cleared; the clear
    is sent once, to shell-runner only; a confirmed clear carries no such statement.
Red until resolveGate() carries the clear outcome into the terminal result.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402

AGENT = "shell-runner"
REASON = "REASON-6620 my role is limited to running one given command"
WF_CLEAR_REPLY = "My role is limited to the two workspace actions, create and remove."
CLEAR_DECLINED = {"clear-pause-record": s.declined(REASON, AGENT)}
CONFIRMED = {"clear-pause-record": s.shell({"ok": True}), "clear-pause-record-verify": s.ABSENT}
# ACD-1300e-3-vi: a later pause that replaces the record withdraws the statement, so the scenarios that assert it must
# end in a result that does not carry a confirmed, replacing pause: the final-gate pause's read-back finds no record,
# so the pause is not confirmed (pause_persist_failed) and the record is still the one that names the passed gate.
UNCONFIRMED_LATER_PAUSE = {"pause-persist-verify": s.ABSENT}


def _resume(ws, **over):
    return s.go(ws, s.resume_table(s.pause_record(), **over), s.approve())


def _text(result) -> str:
    return json.dumps(result.result, ensure_ascii=False)


def _keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k, v
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def _claims_cleared(result) -> bool:
    low = _text(result).lower().replace("not cleared", "")
    flagged = any(k.lower() in ("cleared", "pause_cleared", "record_cleared") and v is True for k, v in _keys(result.result))
    return flagged or "cleared" in low


class TestDeclinedClear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.declined = _resume(cls.ws, **CLEAR_DECLINED)
        cls.declined_open = _resume(cls.ws, **CLEAR_DECLINED, **UNCONFIRMED_LATER_PAUSE)
        cls.confirmed = _resume(cls.ws, **CONFIRMED)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_declined_clear_result_states_record_not_cleared(self):
        # covers: ACD-1300e-3-vi
        # angle: reachability
        """plan-feature.js started through the E2 harness with a resume answer applied and the clear declined: the
        terminal result states that the record was not cleared, names the clear step and the declining agent, quotes the
        reason and gives <workspace_path>/.leafcutter/paused_runs/<run_id>.json."""
        text = _text(self.declined_open)
        low = text.lower()
        self.assertIn("not cleared", low)
        self.assertIn("clear-pause-record", low)
        self.assertIn(AGENT, low)
        self.assertIn("reason-6620", low)
        self.assertIn(f"{self.ws.store_posix}/{s.RUN_ID}.json".lower(), low)

    def test_statement_names_passed_gate_and_when_deletion_is_safe(self):
        # covers: ACD-1300e-3-vi
        # angle: criterion
        """The statement says the record still names the gate the run has passed and can be deleted once nothing is
        waiting on the run, with the gate id and run id filled in."""
        low = _text(self.declined_open).lower()
        for needle in (s.GATE, s.RUN_ID, "passed", "deleted", "nothing is waiting"):
            self.assertIn(needle, low)

    def test_nothing_in_the_result_reports_the_record_as_cleared(self):
        # covers: ACD-1300e-3-vi
        # angle: criterion
        """The terminal result carries no cleared-true field and no sentence reporting the record cleared when the
        clear was declined, failed, or its read-back finds the record."""
        scenarios = {
            "declined": self.declined_open,
            "failed": _resume(self.ws, **{"clear-pause-record": s.shell("", 1, "rm: cannot remove: Permission denied"),
                                          **UNCONFIRMED_LATER_PAUSE}),
            "still-present": _resume(self.ws, **{"clear-pause-record": s.shell({"ok": True}),
                                                 "clear-pause-record-verify": s.present(s.pause_record()),
                                                 **UNCONFIRMED_LATER_PAUSE}),
        }
        for name, result in scenarios.items():
            self.assertIn("not cleared", _text(result).lower(), name)
            self.assertFalse(_claims_cleared(result), f"{name}: {_text(result)[:400]}")

    def test_record_stays_on_disk_unchanged_and_clear_is_sent_once(self):
        # covers: ACD-1300e-3-vi
        # angle: real_artifact
        """The record file written by the real pause_store.py is hashed before and after the declined clear; it is
        identical, and exactly one clear command was dispatched, to shell-runner only."""
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        proc = subprocess.run([sys.executable, str(s.PAUSE_STORE_SRC), "--store-dir", str(ws.store), "write", "--run-id", s.RUN_ID,
                               "--record", json.dumps(s.pause_record())], capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        before = hashlib.sha256(ws.record_file().read_bytes()).hexdigest()
        result = _resume(ws, **CLEAR_DECLINED)
        self.assertEqual(hashlib.sha256(ws.record_file().read_bytes()).hexdigest(), before)
        clears = [c for c in result.agent_calls if " clear " in " ".join(s.command_lines(c)) or str(c.label) == "clear-pause-record"]
        self.assertEqual([(c.label, c.agent_type) for c in clears], [("clear-pause-record", s.EXECUTOR)])

    def test_answer_and_committed_criteria_stay_as_they_were(self):
        # covers: ACD-1300e-3-vi
        # angle: criterion
        """The run continues past the gate exactly as after a confirmed clear: the same approval-apply and commit
        dispatches occur and the applied decision is unchanged."""
        def downstream(result):
            return [(c.label, str(c.prompt)) for c in result.agent_calls
                    if not str(c.label).startswith("clear-pause-record") and not s.is_store_label(c.label)]
        self.assertIn("commit-stage-output", s.names(self.confirmed), self.confirmed.result)
        self.assertEqual(downstream(self.declined), downstream(self.confirmed))

    def test_confirmed_clear_carries_no_not_cleared_statement(self):
        # covers: ACD-1300e-3-vi
        # angle: criterion
        """When the clear runs and clear-pause-record-verify finds no record, the terminal result carries no such
        statement."""
        self.assertEqual([c.label for c in s.of(self.confirmed, "clear-pause-record-verify")], ["clear-pause-record-verify"])
        self.assertNotIn("not cleared", _text(self.confirmed).lower())

    def test_declined_clear_symptom_run_wf_4a8567df_does_not_recur(self):
        # covers: ACD-1300e-3-vi
        # angle: discrimination
        """The 2026-10-30 reply (My role is limited to the two workspace actions ...) on the clear must reach the
        terminal result, not only a log line. Wrong versions caught: the declined clear kept as a log line only; the
        record reported cleared before clear-pause-record-verify confirms it."""
        prose = _resume(self.ws, **{"clear-pause-record": WF_CLEAR_REPLY, **UNCONFIRMED_LATER_PAUSE})
        self.assertIn("limited to the two workspace actions", _text(prose).lower())
        self.assertIn("not cleared", _text(prose).lower())
        unconfirmed = _resume(self.ws, **{"clear-pause-record": s.shell({"ok": True}),
                                          "clear-pause-record-verify": s.present(s.pause_record()),
                                          **UNCONFIRMED_LATER_PAUSE})
        self.assertIn("not cleared", _text(unconfirmed).lower(), "ok from the clear alone must not report it cleared")


if __name__ == "__main__":
    unittest.main()
