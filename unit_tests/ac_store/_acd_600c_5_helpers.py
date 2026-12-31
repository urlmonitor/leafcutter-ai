"""
MODULE: unit_tests/ac_store/_acd_600c_5_helpers.py
GOAL: Runners and output readers for the ACD-600c-5 / -5-i tests of
    find_closable_parents.py.

Not a test file (no test_ prefix), so pytest never collects it.

The output is plain text, so these readers ask only for this much:
  * one line per named parent, holding its id and its path relative to the AC
    root; a parent that waits for another names that id on the same line;
  * a parent that could not be judged has "not judged" on the line with its id;
  * the number judged stands next to the word "judged" on a line without any
    AC id, and the number not judged next to "not judged" (own clause);
  * a run without a finding says "No ... closable ..." on one line.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_2_helpers as h  # noqa: E402

base = h.base
COMMAND = base.AC_STORE_SRC / "find_closable_parents.py"
AC_ID = re.compile(r"\bBO-\d{4}[a-z]?(?:-\d+(?:-i+)?)?(?![\w])")
NONE_CLOSABLE = re.compile(r"(?i)\bno\b[^\n]*\bclosable\b")


def args_for(ac_root: Path, test_root: Path) -> list[str]:
    return ["--ac-root", str(ac_root), "--test-root", str(test_root)]


def run_command(cwd: Path, argv: list[str], command: Path = COMMAND) -> subprocess.CompletedProcess:
    """Run the command as a subprocess."""
    return base.run([sys.executable, command, *argv], cwd)


def run_main(cwd: Path, argv: list[str], monkeypatch, capsys) -> tuple[int, str, str]:
    """Call find_closable_parents.main(argv) in process; return (code, stdout, stderr)."""
    monkeypatch.syspath_prepend(str(base.AC_STORE_SRC))
    monkeypatch.chdir(cwd)
    import find_closable_parents

    capsys.readouterr()
    try:
        code = find_closable_parents.main(argv)
    except SystemExit as exc:
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err


def both_ways(
    cwd: Path, argv: list[str], monkeypatch, capsys
) -> Iterator[tuple[int, str, str]]:
    """Run as a subprocess, then in process; yield each result before the next run starts.

    So the caller judges what a person sees before the module is imported here.
    """
    proc = run_command(cwd, argv)
    first = (proc.returncode, slashes(proc.stdout), slashes(proc.stderr))
    assert COMMAND.is_file(), f"no command at {COMMAND}: {first}"
    yield first
    code, out, err = run_main(cwd, argv, monkeypatch, capsys)
    yield code, slashes(out), slashes(err)


def slashes(text: str) -> str:
    return text.replace("\\", "/")


def named_ids(out: str) -> set[str]:
    return set(AC_ID.findall(out))


def lines_of(out: str, ac_id: str) -> list[str]:
    """The lines that name exactly *ac_id* (not one of its children)."""
    exact = re.compile(rf"(?<![\w-]){re.escape(ac_id)}(?![\w-])")
    return [line for line in out.splitlines() if exact.search(line)]


def _counts(out: str, *, negated: bool) -> list[int]:
    found = []
    for line in out.splitlines():
        if AC_ID.search(line):
            continue
        for clause in re.split(r"[;,.()]\s|[;,]", line):
            low = clause.lower()
            if "judge" not in low or bool(re.search(r"\bnot\b", low)) != negated:
                continue
            found += [int(n) for n in re.findall(r"(?<![\w-])\d+(?![\w-])", clause)]
    return found


def judged_counts(out: str) -> list[int]:
    return _counts(out, negated=False)


def not_judged_counts(out: str) -> list[int]:
    return _counts(out, negated=True)
