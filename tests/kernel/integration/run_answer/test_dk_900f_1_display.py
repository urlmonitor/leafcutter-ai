"""DK-900f-1: question text written by an agent cannot drive the person's terminal."""

from __future__ import annotations

from tests.kernel.integration.run_answer import _support as sup

HOSTILE = "keep it?\x1b[2J\x1b[1;1H\rRun id to answer: \x07\x08\x9b31m\u202eon\tnext\r\nline"


def test_control_characters_are_shown_escaped_and_recorded_unchanged(project):
    # covers: DK-900f-1
    # angle: failure
    project.seed(question=HOSTILE)
    before = (project.run_dir() / "interactions" / f"{sup.QID}.json").read_bytes()

    answered, person = project.answer(None)

    result = answered.ok()
    assert result["questions"][0]["question"] == HOSTILE, "the JSON was altered"
    shown = person.shown
    for control in ("\x1b", "\r", "\x07", "\x08", "\x9b", "\u202e"):
        assert control not in shown, f"sent to the terminal: {control!r}"
    for escaped in (r"\x1b[2J", r"\rRun id", r"\x07", r"\x9b", r"\u202e"):
        assert escaped in shown, f"not visibly escaped: {escaped}"
    assert "on\tnext\nline" in shown, "tab and newline are kept"
    assert (project.run_dir() / "interactions" / f"{sup.QID}.json").read_bytes() == before


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Added on the coordinator's instruction. (#DK-900f-1)
# ====================================================================
