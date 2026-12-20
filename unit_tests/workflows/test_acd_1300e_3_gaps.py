"""
MODULE: test_acd_1300e_3_gaps
GOAL: Behavioural tests, through the E2 workflow harness, for four obligations of ACD-1300e-3 that the other
    test_acd_1300e_3_*.py files leave unpinned:
      B  (ACD-1300e-3-vi it_requirements) a later pause of the same run, which replaces the record, withdraws the
         not-cleared statement ("because the record then names the gate the run is waiting on"); a later pause that
         does NOT replace the record leaves it;
      E  (ACD-1300e-3-v it_requirements) "when attempts returned different kinds of reply, the message reports what
         each attempt returned" (declined, declined, unreadable and the reverse);
      G2 (ACD-1300e-3-ii it_requirements, "Inert values") "A value that cannot be made inert stops the step with a
         named error and is never sent" -- a run id holding a quote or $( is not sent in any command;
      G3 (ACD-1300e-3 delivers_to) a reply that is neither a result nor a decline is "kept as received, quoted up to
         2 KB" in the look-up's message too.
    Not tested, with the reason: the [plan-feature][WARNING] lines (log() is a no-op stub in the harness, so a test
    could not observe them) and the <output_root> location (the harness runs the raw template, so it has no output
    root to vary).
Red until the coder implements each of these.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402

DECLINED_CLEAR = {"clear-pause-record": s.declined("REASON-5512 my role is limited", "shell-runner")}


def _text(result) -> str:
    return json.dumps(result.result, ensure_ascii=False)


# ---------------------------------------------------------------- B: the statement is withdrawn by a replacing pause
def test_later_pause_that_replaces_the_record_withdraws_the_not_cleared_statement():
    # covers: ACD-1300e-3-vi
    # angle: discrimination
    """Resume past gate-ba with the clear declined; the run then pauses again at its next gate and that pause is
    written and confirmed (the record now names the gate the run waits on). The paused result must not say the
    record was not cleared and carries no pause_record_note. Wrong version caught: the statement stays on every
    later result of the run, including a pause that replaced the record."""
    ws = s.Workspace()
    try:
        result = s.go(ws, s.resume_table(s.pause_record(), **DECLINED_CLEAR), s.approve())
        assert s.of(result, "clear-pause-record"), "the clear was never attempted"
        assert s.of(result, "pause-persist-verify"), "the run did not pause again"
        assert s.terminal(result)["status"] == "paused_awaiting_input", result.result
        assert "not cleared" not in _text(result).lower(), _text(result)[:600]
        assert "pause_record_note" not in result.result, _text(result)[:600]
    finally:
        ws.cleanup()


def test_later_pause_that_fails_to_write_keeps_the_not_cleared_statement():
    # covers: ACD-1300e-3-vi
    # angle: failure
    """Control for the withdrawal: the later pause's write fails and its read-back finds no record, so nothing
    replaced the old record and the statement stays on the pause_persist_failed result. Wrong version caught: the
    statement withdrawn when a later pause is merely attempted, not when it replaced the record."""
    ws = s.Workspace()
    try:
        over = {**DECLINED_CLEAR, "pause-persist": s.shell("", 2, "OSError: disk full"), "pause-persist-verify": s.ABSENT}
        result = s.go(ws, s.resume_table(s.pause_record(), **over), s.approve())
        assert s.terminal(result)["status"] == "pause_persist_failed", result.result
        assert "not cleared" in _text(result).lower(), _text(result)[:600]
    finally:
        ws.cleanup()


# ---------------------------------------------------------------- E: every attempt's reply is reported
def _lookup_over(base: str, *replies) -> dict:
    labels = (base, base + "-retry-1", base + "-retry-2")
    return dict(zip(labels, replies))


def _mixed_resume(base: str, *replies):
    ws = s.Workspace()
    try:
        result = s.go(ws, s.resume_table(s.pause_record(), **_lookup_over(base, *replies)), s.approve())
        return result, s.terminal(result)
    finally:
        ws.cleanup()


def test_peek_declined_twice_then_unreadable_reports_each_attempt():
    # covers: ACD-1300e-3-v
    # angle: discrimination
    """Attempts 1 and 2 of the look-up are declined with distinct reasons and attempt 3 is unreadable prose: the
    pause_record_unreadable message reports what each attempt returned (both reasons and the unreadable reply).
    Wrong version caught: only the last attempt's failure is kept."""
    result, out = _mixed_resume("peek-pause-record", s.declined("REASON-A1 first decline", "worktree-agent"),
                                s.declined("REASON-A2 second decline", "worktree-agent"), "UNREADABLE-A3 plain prose")
    assert out["status"] == "pause_record_unreadable", out
    assert len(s.of(result, "peek-pause-record")) == 3
    low = out["message"].lower()
    for needle in ("reason-a1", "reason-a2", "unreadable-a3"):
        assert needle in low, f"{needle!r} missing: {out['message'][:600]}"


def test_peek_unreadable_twice_then_declined_reports_each_attempt():
    # covers: ACD-1300e-3-v
    # angle: discrimination
    """Attempts 1 and 2 are unreadable and attempt 3 is declined: the message reports the decline (step, agent,
    reason) and what the two unreadable attempts returned. Wrong version caught: only the last attempt's failure is
    kept."""
    result, out = _mixed_resume("peek-pause-record", "UNREADABLE-B1 prose", "UNREADABLE-B2 prose",
                                s.declined("REASON-B3 third is a decline", "worktree-agent"))
    assert out["status"] == "pause_record_unreadable", out
    low = out["message"].lower()
    for needle in ("peek-pause-record", "worktree-agent", "reason-b3", "unreadable-b1", "unreadable-b2"):
        assert needle in low, f"{needle!r} missing: {out['message'][:600]}"


def test_resume_read_declined_then_unreadable_reports_each_attempt():
    # covers: ACD-1300e-3-v
    # angle: discrimination
    """The same rule for the resume read (read-pause-record), the look-up having succeeded: declined, unreadable,
    declined with three distinct markers, all three in the message."""
    result, out = _mixed_resume("read-pause-record", s.declined("REASON-C1", "shell-runner"), "UNREADABLE-C2 prose",
                                s.declined("REASON-C3", "shell-runner"))
    assert out["status"] == "pause_record_unreadable", out
    low = out["message"].lower()
    for needle in ("reason-c1", "unreadable-c2", "reason-c3"):
        assert needle in low, f"{needle!r} missing: {out['message'][:600]}"


# ---------------------------------------------------------------- G3: an unreadable look-up reply is quoted
def test_unreadable_lookup_reply_is_quoted_as_received_up_to_2kb():
    # covers: ACD-1300e-3
    # angle: criterion
    """Every look-up attempt returns a reply that ran but is not a record: the message quotes the reply as received,
    bounded to 2 KB (a 5 KB stdout is cut to 2 KB), per the contract 'a reply that is neither (kept as received,
    quoted up to 2 KB)'."""
    big = s.shell("ALLUNREAD-MARK " + "Z" * 5000)
    result, out = _mixed_resume("peek-pause-record", big, big, big)
    assert out["status"] == "pause_record_unreadable", out
    assert "ALLUNREAD-MARK" in out["message"], out["message"][:400]
    assert "Z" * 1900 in out["message"] and "Z" * 2100 not in out["message"], "quote is bounded to about 2 KB"


# ---------------------------------------------------------------- G2: an unsafe run id is never sent
UNSAFE_RUN_IDS = ['r"x', "r$(id)", "r`id`", "r;rm", "r x"]


def test_unsafe_run_id_stops_the_pause_with_a_named_error_and_sends_no_command():
    # covers: ACD-1300e-3-ii
    # angle: failure
    """A run id holding a quote, $(, a backtick, a semicolon or a space cannot be made inert: the run ends with an error
    result that names the run id (not a pause, not ok) and no dispatch of any kind carries the value. Wrong version
    caught: the value double-quoted and escaped, then sent. Control: a safe run id pauses normally."""
    for bad in UNSAFE_RUN_IDS:
        ws = s.Workspace()
        try:
            result = s.go(ws, s.pause_table(), {"run_id": bad})
            sent = [c.label for c in s.store_calls(result)]  # every pause-store command carries --run-id
            assert sent == [], f"{bad!r} was sent (escaped) in {sent}"
            out = s.terminal(result)
            assert out["status"] not in ("paused_awaiting_input", "ok", "nothing_to_resume"), (bad, out)
            assert bad in json.dumps(out, ensure_ascii=False) or json.dumps(bad)[1:-1] in json.dumps(out), (bad, out)
        finally:
            ws.cleanup()
    ws = s.Workspace()
    try:
        safe = s.go(ws, s.pause_table(), {"run_id": "run-ok_1.2"})
        assert s.terminal(safe)["status"] == "paused_awaiting_input", safe.result
    finally:
        ws.cleanup()


def test_unsafe_run_id_on_resume_sends_no_look_up_and_applies_no_answer():
    # covers: ACD-1300e-3-ii
    # angle: failure
    """Resumed with an unsafe run id, the look-up is not sent with it and no answer is applied or recorded."""
    bad = 'r"x$(id)'
    ws = s.Workspace()
    try:
        result = s.go(ws, s.resume_table(s.pause_record()), {**s.approve(), "run_id": bad})
        assert [c.label for c in s.store_calls(result)] == [], "a pause-store command carrying the unsafe run id was sent"
        assert not [c.label for c in result.agent_calls if s.AUTHORING.fullmatch(str(c.label)) or str(c.label) == "clear-pause-record"]
    finally:
        ws.cleanup()
