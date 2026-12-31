"""`leafcutter answer` as its own process at a real terminal, and what is left of the input after.

    python -I _typed.py <code root> <job file>

The job file names the driver arguments, the typed inputs and the result file. On POSIX the test
types into the pseudo terminal. On Windows this process owns a console and writes each input into
that console's input buffer when the command asks for it, which is what a paste does.
"""

from __future__ import annotations

import io
import json
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any


def _type_into_console(text: str) -> None:
    """Put key presses into this process's Windows console."""
    if sys.platform != "win32":
        raise AssertionError("only a Windows console can be typed into here")
    import ctypes
    from ctypes import wintypes

    class Key(ctypes.Structure):
        _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("vk", wintypes.WORD),
                    ("scan", wintypes.WORD), ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]

    class Record(ctypes.Structure):
        _fields_ = [("type", wintypes.WORD), ("key", Key)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    kernel32.WriteConsoleInputW.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    records = (Record * (len(text) * 2))()
    for at, char in enumerate(text.replace("\n", "\r")):
        for half, down in enumerate((1, 0)):
            key = Key(down, 1, 13 if char == "\r" else 0, 0, char, 0)
            records[2 * at + half] = Record(1, key)
    written = wintypes.DWORD()
    if not kernel32.WriteConsoleInputW(
            kernel32.GetStdHandle(-10), records, len(records), ctypes.byref(written)):
        raise ctypes.WinError(ctypes.get_last_error())


def _left_in_input() -> str:
    """What the shell would get next: everything typed that the command did not take."""
    found = ""
    if sys.platform == "win32":
        import msvcrt

        time.sleep(0.5)
        while msvcrt.kbhit():
            found += msvcrt.getwch()
        return found
    import os
    import select
    import termios

    settings = termios.tcgetattr(0)
    settings[3] &= ~termios.ICANON
    termios.tcsetattr(0, termios.TCSANOW, settings)
    while select.select([0], [], [], 0.5)[0]:
        found += os.read(0, 65536).decode("utf-8", "replace")
    return found


def main(argv: list[str]) -> int:
    code_root, job_file = argv
    sys.path.insert(0, code_root)
    job: dict[str, Any] = json.loads(Path(job_file).read_text(encoding="utf-8"))
    from kernel.graphs import cli
    from kernel.graphs.answering import dialogue
    from tests.kernel.integration.run_answer import _driver

    code_root_, install, pid_dir, config_dir = job["driver"]
    seam: dict[str, Any] = {
        "routes": _driver.routes(), "config_dir": Path(config_dir),
        "worker_command": _driver.worker_command(code_root_, install, pid_dir, config_dir)}
    if sys.platform == "win32":
        inputs = list(job["inputs"])

        class Typing(dialogue.RealConsole):
            def read(self, prompt: str) -> str | None:
                if inputs:
                    _type_into_console(inputs.pop(0))
                return super().read(prompt)

        seam["console"] = Typing()
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(["answer"], install_root=Path(install), **seam)
    result = {"code": code, "out": out.getvalue(), "left": _left_in_input()}
    Path(job["result"]).write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
