"""DK-900f-1 / DK-900d-3: what the person pastes at `leafcutter answer` arrives whole or not at
all, and none of it is left for the shell. A real process at a real terminal: a pseudo terminal
on POSIX, an own console on Windows."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.run_answer import _support as sup

TYPED = Path(__file__).resolve().parent / "_typed.py"
_PROMPTS = ("Run id to answer", "Your answer")
_SECONDS = 120


def _at_a_pseudo_terminal(command: list[str], inputs: list[str]) -> str:
    """Run the command on a pseudo terminal and type each input when it is asked for."""
    import select

    master, slave = os.openpty()
    shown = b""

    def pump() -> None:
        nonlocal shown
        while select.select([master], [], [], 0.05)[0]:
            shown += os.read(master, 65536)

    try:
        process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave,
                                   env=sup.clean_env(), start_new_session=True)
        deadline = time.monotonic() + _SECONDS
        waiting = list(zip(_PROMPTS, inputs, strict=True))
        while process.poll() is None:
            assert time.monotonic() < deadline, shown[-2000:]
            pump()
            if waiting and waiting[0][0].encode() in shown:
                data = waiting.pop(0)[1].encode()
                for at in range(0, len(data), 512):
                    os.write(master, data[at:at + 512])
                    pump()
        pump()
    finally:
        os.close(master)
        os.close(slave)
    return shown.decode("utf-8", "replace")


def _at_an_own_console(command: list[str]) -> str:
    """Run the command with a console of its own, hidden; it types into it itself."""
    if sys.platform != "win32":
        raise AssertionError("only a Windows console can be typed into here")
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags = subprocess.STARTF_USESHOWWINDOW
    hidden.wShowWindow = 0
    subprocess.run(command, env=sup.clean_env(), startupinfo=hidden, timeout=_SECONDS,
                   creationflags=subprocess.CREATE_NEW_CONSOLE,
                   check=True)
    return ""


def _answer_by_typing(project: Any, answer: str) -> dict[str, Any]:
    """Type the run id and then ``answer`` (exactly as given) at `leafcutter answer`."""
    project.seed(choices=("approve", "edit", "cancel"))
    job = project.base / "typed.json"
    result = project.base / "typed-result.json"
    inputs = [f"{sup.RUN}\n", answer]
    job.write_text(json.dumps({
        "driver": [str(sup.ROOT), str(project.install), str(project.pid_dir),
                   str(project.config_dir)],
        "inputs": inputs, "result": str(result)}), encoding="utf-8")
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(TYPED), str(sup.ROOT), str(job)]
    if sys.platform == "win32":
        shown = _at_an_own_console(command)
    else:
        shown = _at_a_pseudo_terminal(command, inputs)
    assert result.is_file(), shown[-3000:]
    done = json.loads(result.read_text(encoding="utf-8"))
    done["answer"] = json.loads(done["out"].strip().splitlines()[-1])
    return done


def _assert_refused(project: Any, done: dict[str, Any]) -> str:
    assert done["code"] != 0, done["answer"]
    reason = done["answer"]["reason"]
    assert reason["code"] == "input_incomplete", reason
    project.assert_still_waiting()
    assert done["left"] == "", "typed text is left for the shell"
    return reason["text"]


def _assert_recorded(project: Any, done: dict[str, Any], text: str) -> None:
    assert done["code"] == 0, done["answer"]
    assert project.entry()["submission"]["response"] == {"choice_id": "edit", "free_text": text}
    assert done["left"] == ""
    project.finished()


@pytest.mark.parametrize("pasted", [
    'edit -- Zeile "eins" äöü\nzweite Zeile: keep the L1\ndritte\n',
    'edit -- first line\nrm -rf everything',
    '\nedit -- after an empty line\n',
], ids=["three-lines", "no-final-newline", "empty-first-line"])
def test_a_pasted_text_of_several_lines_is_refused_and_taken_off_the_terminal(project, pasted):
    # covers: DK-900f-1
    # covers: DK-900d-3
    # angle: failure
    done = _answer_by_typing(project, pasted)

    assert "one line" in _assert_refused(project, done)


@pytest.mark.parametrize("length", [3000, 6000])
def test_a_long_line_arrives_whole_or_is_refused_never_cut(project, length):
    # covers: DK-900f-1
    # covers: DK-900d-3
    # angle: boundary
    text = "a" * length + "END"

    done = _answer_by_typing(project, f"edit -- {text}\n")

    if length > 4095 and sys.platform != "win32":  # the terminal itself keeps only 4095 bytes
        assert "too long" in _assert_refused(project, done)
    else:
        _assert_recorded(project, done, text)


def test_a_final_empty_line_is_not_taken_for_a_second_line(project):
    # covers: DK-900f-1
    # angle: boundary
    done = _answer_by_typing(project, "edit -- keep it short\n\n")

    _assert_recorded(project, done, "keep it short")


class _Typist(sup.Person):
    """A person whose console still holds input after the reads named in ``partial``."""

    def __init__(self, *lines: Any, partial: tuple[int, ...] = ()) -> None:
        super().__init__(*lines)
        self.partial = partial
        self.drained_after: list[int] = []

    def incomplete(self) -> str | None:
        self.drained_after.append(self.reads)
        return "more arrived" if self.reads in self.partial else None


def test_an_incomplete_confirmation_cancels_nothing(project):
    # covers: DK-900f-1
    # angle: failure
    project.seed(choices=("approve", "cancel"))
    person = _Typist(sup.RUN, ":cancel", "y", partial=(3,))

    done = project.call("answer", console=person)

    assert done.refused("input_incomplete")
    project.assert_still_waiting()


@pytest.mark.parametrize("lines", [("q",), ("no-such-run",)], ids=["leaving", "refused"])
def test_what_is_still_typed_is_taken_off_however_the_command_ends(project, lines):
    # covers: DK-900f-1
    # angle: boundary
    project.seed()
    person = _Typist(*lines)

    project.call("answer", console=person)

    assert person.drained_after[-1:] == [1]


def test_a_line_cut_in_the_middle_of_a_character_is_not_taken(monkeypatch):
    # covers: DK-900f-1
    # angle: failure
    from kernel.graphs.answering import dialogue
    from kernel.interaction import os_user

    class Cut:
        def readline(self) -> str:
            raise UnicodeDecodeError("utf-8", b"\xc3", 0, 1, "unexpected end of data")

        def fileno(self) -> int:
            return 0

    monkeypatch.setattr(dialogue.sys, "stdin", Cut())
    monkeypatch.setattr(os_user, "take_pending", lambda fileno, quiet_s: "")
    console = dialogue.RealConsole()

    console.read("")
    why = console.incomplete()

    assert why and "None" not in why, why
