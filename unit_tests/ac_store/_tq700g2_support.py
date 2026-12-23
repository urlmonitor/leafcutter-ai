"""Shared support for the TQ-700g-2 / -i / -ii tests: the per-test entry of the step's answer.

Builds on ``_tq700g1_support`` (command line, deployed-step runner). Every test drives the DEPLOYED
step from the shared reference layout as a subprocess and reads the printed answer only.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g1_support as S  # noqa: E402

EIGHT_FIELDS = ("nodeid", "file", "function", "case_id", "outcome", "kind", "covers", "message")
FX = "FX-100a-1"

# The suite's own ini: collect the AC's t_* names, and let pytest name non-ASCII case ids as-is.
INI = (
    "[pytest]\n"
    "python_functions = t_* test_*\n"
    "disable_test_id_escaping_and_forfeit_all_rights_to_community_support = true\n"
)

FX_FAILING = '''\
import pytest


def t_pass():
    # covers: FX-100a-1
    assert 1 + 1 == 2


def t_fail():
    # covers: FX-100a-1
    assert 1 == 2


@pytest.mark.parametrize("value", ["x", "y"], ids=["a", "b"])
def t_param(value):
    # covers: FX-100a-1
    assert value in ("x", "y")
'''
FX_FIXED = FX_FAILING.replace("assert 1 == 2", "assert 2 == 2")

CASES = '''\
import pytest


@pytest.mark.parametrize(
    "n",
    [pytest.param(1, id="first"), pytest.param(2, id="with space"), pytest.param(3, id="é-2")],
)
def test_cases(n):
    # covers: TQ-700g-2-i
    assert n != 2
'''

# Decorator that keeps no name and no source of the wrapped function (functools-free).
FUNCTIONS = '''\
import asyncio

import pytest


def keeps_name(fn):
    import functools

    @functools.wraps(fn)
    def inner_preserved(*args, **kwargs):
        return fn(*args, **kwargs)
    return inner_preserved


def loses_name(fn):
    def zz_inner_wrapper(*args, **kwargs):
        return fn(*args, **kwargs)
    return zz_inner_wrapper


async def test_async():
    # covers: TQ-700g-2-ii
    await asyncio.sleep(0)


@keeps_name
def test_wrapped():
    # covers: TQ-700g-2-ii
    assert True


@loses_name
def test_renamed():
    # covers: TQ-700g-2-ii
    assert True


class TestK:
    def test_m(self):
        # covers: TQ-700g-2-ii
        assert True


# A case id holding "::" makes the node id text unusable for finding the function's name.
@pytest.mark.parametrize("v", [1], ids=["a::b"])
def test_param_colons(v):
    # covers: TQ-700g-2-ii
    assert v == 1
'''


def project(tmp: Path, name: str, body: str) -> Path:
    """A throwaway project holding one test file ``tests/<name>``."""
    return S.make_project(tmp / "proj", {name: body}, ini=INI)


def run(layout: Path, root: Path, rel: str, *extra: str):
    """Run the deployed step on one file; return (answer dict, finished process).

    The answer is decoded as UTF-8 here, so the step's own encoding is part of what is proved.
    """
    cmd = S.command(layout, S.path_request(root, rel, *extra))
    proc = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    text = proc.stdout.decode("utf-8")
    assert text.strip(), f"stdout is empty; stderr was:\n{proc.stderr.decode('utf-8', 'replace')}"
    answer = json.loads(text)
    assert isinstance(answer, dict), answer
    return answer, proc


def tests_of(answer: dict) -> list[dict]:
    assert isinstance(answer.get("tests"), list) and answer["tests"], answer
    return answer["tests"]


def by_function(answer: dict, function: str) -> list[dict]:
    return [t for t in tests_of(answer) if t.get("function") == function]


def cover_ids(entry: dict) -> list[str]:
    """The AC ids of an entry's covers, whether items are plain ids or ``{ac_id, ...}`` objects."""
    return [c["ac_id"] if isinstance(c, dict) else c for c in entry.get("covers") or []]


def every_case_covering_passed(answer: dict, ac_id: str) -> bool:
    """ac_proof's stated decision, applied to the answer alone: every case of every test that
    covers *ac_id* passed, and at least one such test exists. No re-run, no text parsing."""
    linked = [t for t in tests_of(answer) if ac_id in cover_ids(t)]
    return bool(linked) and all(t["outcome"] == "passed" for t in linked)


def rerun_args(entry: dict) -> list[str]:
    """The step's own argument list taken from an entry's rerun_command (a list, never a string)."""
    command = entry.get("rerun_command")
    assert isinstance(command, list) and command, f"rerun_command must be an argument list: {command!r}"
    assert all(isinstance(a, str) for a in command), command
    for index, item in enumerate(command):
        if item.endswith("run_tests.py"):
            return command[index + 1:]
    return command
