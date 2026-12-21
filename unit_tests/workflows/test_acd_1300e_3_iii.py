"""
MODULE: test_acd_1300e_3_iii
GOAL: Behavioural tests for ACD-1300e-3-iii -- a pause record whose text holds quotes and shell characters is stored
    and read back unchanged. The record crosses the command line as ONE percent-encoded argument
    (pause_store.py --record-encoded) holding only letters, digits, - _ . and %, so nothing is quoted, expanded or
    split by the shell; the stored file is read back as UTF-8 JSON character for character.
The Given text is the AC's own: summary "...(JSON Parse error: Unexpected token 'X')" and two request lines with
single and double quotes, a dollar sign, a backtick, a backslash, a line break and non-ASCII text.
Red until plan-feature.js carries the record encoded and pause_store.py decodes it.
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402
from _pause_shell_reply import written_record  # noqa: E402

LINE_1 = "Don't drop the user's \"approved\" drafts; keep $HOME and `pwd` literal \\ done"
LINE_2 = "Größe: 5 – ok"
REQUEST = LINE_1 + "\n" + LINE_2
# Not valid JSON, so the rule check reports "the check produced no readable report (... Unexpected token 'X' ...)".
BAD_RULE_CHECK = {"output": "Xnot json", "exit_code": 0, "stderr": ""}


def _pause(ws, user_input=REQUEST, run_id=s.RUN_ID, **over):
    return s.go(ws, s.pause_table(**{"rule-check-ba": BAD_RULE_CHECK, **over}), {"run_id": run_id}, user_input)


def _persist_for_real(ws, result, codepage=None):
    proc = s.run_for_real(s.command_of(s.of(result, "pause-persist")[0]), cwd=ws.path.parent, codepage=codepage)
    return proc


def _on_disk(ws, run_id=s.RUN_ID):
    return json.loads(ws.record_file(run_id).read_text(encoding="utf-8"))


class TestQuoteLadenRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.first = _pause(cls.ws)
        cls.proc = _persist_for_real(cls.ws, cls.first)
        cls.record = _on_disk(cls.ws) if cls.ws.record_file().is_file() else None

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_quote_laden_record_run_ends_waiting_with_record_on_disk(self):
        # covers: ACD-1300e-3-iii
        # angle: real_artifact
        """The captured pause-persist command, run for real through bash against a temporary store, exits 0 and the
        record file exists (read as UTF-8); a run whose read-back returns that real record ends paused_awaiting_input."""
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr.decode("utf-8", "replace"))
        self.assertIsNotNone(self.record, "no record file on disk")
        confirmed = _pause(self.ws, **{"pause-persist-verify": s.present(self.record)})
        self.assertEqual(s.terminal(confirmed)["status"], "paused_awaiting_input")

    def test_record_holds_summary_and_both_request_lines_character_for_character(self):
        # covers: ACD-1300e-3-iii
        # angle: real_artifact
        """The record file written by the real pause_store.py, read back as UTF-8 JSON, holds the rule-check summary
        and both request lines exactly: single and double quotes, backslash, dollar sign, backtick, line break and the
        non-ASCII text Größe: 5 – ok."""
        self.assertIsNotNone(self.record)
        texts = list(s.strings_in(self.record))
        self.assertTrue(any("Unexpected token 'X'" in t for t in texts), "summary missing or altered")
        for line in (LINE_1, LINE_2):
            self.assertTrue(any(line in t for t in texts), f"request line not held character for character: {line!r}")
        self.assertTrue(any(REQUEST in t for t in texts), "the two request lines lose their line break")

    def test_no_text_is_expanded_as_a_command_on_the_way(self):
        # covers: ACD-1300e-3-iii
        # angle: boundary
        """The argument that carries the record holds only letters, digits, - _ . and %; after the real run the stored
        record contains the literal text $HOME and the literal backticked pwd, not a path or command output."""
        cmd = s.command_of(s.of(self.first, "pause-persist")[0])
        self.assertRegex(s.encoded_arg(cmd), r"^[A-Za-z0-9_.%-]+$")
        self.assertIsNotNone(self.record)
        texts = " ".join(s.strings_in(self.record))
        self.assertIn("$HOME", texts)
        self.assertIn("`pwd`", texts)

    def test_resume_shows_the_same_summary_and_request_lines(self):
        # covers: ACD-1300e-3-iii
        # angle: seam
        """The captured read command, run for real with the console code page forced to a non-UTF-8 value, prints
        ASCII-safe JSON; fed back as the relayed stdout of the resume read, the resumed run applies it and the record
        it carries shows the identical summary and request lines."""
        probe = s.go(self.ws, s.resume_table(self.record), s.approve())
        read_cmd = s.command_of(s.of(probe, "peek-pause-record")[0])
        proc = s.run_for_real(read_cmd, cwd=self.ws.path.parent, codepage="cp1252")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        raw = proc.stdout.decode("ascii")  # raises unless the output is ASCII-safe
        shown = json.loads(raw)["record"]
        self.assertEqual(shown, self.record)
        reply = s.shell(raw)
        resumed = s.go(self.ws, s.resume_table(None, **{"peek-pause-record": reply, "read-pause-record": reply}), s.approve())
        self.assertIn("commit-stage-output", s.names(resumed), resumed.result)


class TestSpecialCharacters(unittest.TestCase):
    def _record_for(self, user_input, **over):
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        result = _pause(ws, user_input, **over)
        proc = _persist_for_real(ws, result)
        self.assertEqual(proc.returncode, 0, f"{user_input!r}: " + proc.stderr.decode("utf-8", "replace"))
        self.assertTrue(ws.record_file().is_file(), f"no record for {user_input!r}")
        return _on_disk(ws), result

    def test_single_quote_in_record_does_not_break_the_write(self):
        # covers: ACD-1300e-3-iii
        # angle: discrimination
        """A record containing a single quote (Unexpected token 'X') is written and read back; so are a dollar sign
        and a backtick alone. Wrong versions caught: only the single quote escaped while a quoted argument is kept;
        the record in double quotes so $ and backtick expand; the escaping of characters encodeURIComponent leaves
        alone (! ' ( ) * ~) dropped."""
        record, first = self._record_for("plain request")
        self.assertTrue(any("Unexpected token 'X'" in t for t in s.strings_in(record)))
        for text in ("keep $HOME literal", "keep `pwd` literal", "a (b) * c ! d ~ e 'f'"):
            record, _ = self._record_for(text)
            self.assertTrue(any(text in t for t in s.strings_in(record)), f"{text!r} lost or expanded")
        cmd = s.command_of(s.of(first, "pause-persist")[0])
        self.assertNotRegex(s.encoded_arg(cmd), r"[!'()*~]")


class TestReadBackConfirmsEveryField(unittest.TestCase):
    """ACD-1300e-3-iii it_requirement (ACD-2100a-4): the persist read-back confirms that the record read back carries
    every field the run sent, with the same value, and not merely that a record exists. A command altered on the way
    ends as an unconfirmed pause (pause_persist_failed), never as waiting. Today pauseAtGate checks only
    `exists === true`. The sent record is taken from the real pause-persist command the run dispatched."""

    ws: s.Workspace

    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.first = _pause(cls.ws)
        cls.sent = written_record(s.of(cls.first, "pause-persist")[0].prompt)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def _status(self, **over) -> str:
        return s.terminal(_pause(self.ws, **over))["status"]

    def test_stale_covered_route_record_read_back_is_not_a_confirmed_pause(self):
        # covers: ACD-1300e-3-iii
        # covers: ACD-1300e-3-iv
        # angle: discrimination
        """The write step pause-persist declines and the read-back returns an OLDER record of the same run id that
        names covered-route-gate while the run pauses at gate-ba (the 2026-11-04 symptom,
        KI-ACD-20261104-covered-route-answer-dropped-when-the-resume-re-triages; KI-BO-20261022 occurrence 4). The run
        ends pause_persist_failed, never paused_awaiting_input. Wrong version caught: the read-back checks only that
        a record exists."""
        stale = {"run_id": s.RUN_ID, "gate_id": "covered-route-gate", "status": "paused_awaiting_input",
                 "question": {"type": "single_choice", "gate_id": "covered-route-gate", "options": ["cancel", "amend", "force"]},
                 "context": {"route": "covered", "existing_acs": ["ACD-9101"]}}
        status = self._status(**{"pause-persist": s.declined("not one of my actions"), "pause-persist-verify": s.present(stale)})
        self.assertEqual(status, "pause_persist_failed")

    def test_read_back_differing_in_one_context_value_is_unconfirmed(self):
        # covers: ACD-1300e-3-iii
        # covers: ACD-1300e-3-iv
        # angle: discrimination
        """The write succeeds, but the record read back differs from the one sent in a single context value (what a
        mistyped encoded argument produces). The run ends pause_persist_failed. Wrong versions caught: only existence
        checked; only run_id and gate_id compared."""
        altered = copy.deepcopy(self.sent)
        altered["context"]["request"] = altered["context"]["request"] + " (altered)"
        self.assertNotEqual(altered, self.sent)
        status = self._status(**{"pause-persist": s.shell({"ok": True}), "pause-persist-verify": s.present(altered)})
        self.assertEqual(status, "pause_persist_failed")

    def test_read_back_missing_a_sent_field_is_unconfirmed(self):
        # covers: ACD-1300e-3-iii
        # angle: boundary
        """The read-back lacks one field the run sent (the question): the run ends pause_persist_failed."""
        short = {k: v for k, v in self.sent.items() if k != "question"}
        status = self._status(**{"pause-persist": s.shell({"ok": True}), "pause-persist-verify": s.present(short)})
        self.assertEqual(status, "pause_persist_failed")

    def test_read_back_equal_to_what_was_sent_is_a_waiting_pause(self):
        # covers: ACD-1300e-3-iii
        # angle: criterion
        """Control row: the read-back record equals what was sent, so the run ends paused_awaiting_input; a store that
        adds a field of its own (a write time) is still a confirmed pause."""
        exact = self._status(**{"pause-persist": s.shell({"ok": True}), "pause-persist-verify": s.present(self.sent)})
        self.assertEqual(exact, "paused_awaiting_input")
        extra = self._status(**{"pause-persist": s.shell({"ok": True}),
                                "pause-persist-verify": s.present({**self.sent, "written_at": "2026-11-05T10:00:00Z"})})
        self.assertEqual(extra, "paused_awaiting_input")


if __name__ == "__main__":
    unittest.main()
