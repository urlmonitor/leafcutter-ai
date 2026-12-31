"""
MODULE: unit_tests/build_orchestration/test_bo_2400a_4_v_signature.py
GOAL: Tests for criterion BO-2400a-4-v: a signature is equal for the same failure and
      differs when anything but the run's own folders and addresses differs; failed
      old tests have an entry, too.
"""
from __future__ import annotations

import itertools
import subprocess
from pathlib import Path

import pytest

from unit_tests.build_orchestration.test_bo_2400a_4_v import (
    AC,
    verify_green_and_coverage,
    verify_red_baseline,
)
from unit_tests.build_orchestration._fast_lane_test_support import (
    _make_git_worktree,
    _write,
    _write_approved_ac,
)

_HEAD = f"import os, sys, tempfile\nimport pytest\n\n\ndef test_it(tmp_path):\n    # covers: {AC}\n"


#: Each x.py gets another size, so Python never runs the compiled file of the one before.
_SIZES = itertools.count(1)


def _project(tmp_path: Path, monkeypatch, name: str, body: str) -> Path:
    """A project without pytest settings whose one test runs *body*; it imports x.py."""
    work = _make_git_worktree(tmp_path / name)
    head = _HEAD + "    sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))\n    import x\n"
    _write(work / "tests" / "test_x.py", head + "".join(f"    {line}\n" for line in body.splitlines()))
    if not (tmp_path / "ac").exists():
        _write_approved_ac(tmp_path / "ac", AC)
    monkeypatch.chdir(work)
    return work


def _signature(tmp_path: Path, work: Path, check, value: str) -> str:
    """The signature of the test's failure while x.VALUE is *value*."""
    _write(work / "x.py", f"VALUE = {value}  # {'.' * next(_SIZES)}\n")
    answer = check(ac_ids=[AC], test_root=work, ac_root=tmp_path / "ac")
    (error,) = answer.get("errors", [])
    return error["signature"]


_LONG = "{{'alpha': 'a' * 40, 'count': {}, 'beta': 'b' * 40}}"


@pytest.mark.parametrize("body, before, after", [
    pytest.param("assert x.VALUE == 'sold', 'wrong badge'", "None", "'gone'", id="own-message"),
    pytest.param(f"assert x.VALUE == {_LONG.format(3)}", _LONG.format(1), _LONG.format(2),
                 id="shortened-first-line"),
    pytest.param("assert x.VALUE == 'C:/out/report.md'", "'C:/old/a.txt'", "'C:/wrong/b.txt'",
                 id="drive-path"),
    pytest.param("raise OSError(f'cannot read {x.VALUE}')", "'/usr/old/a.txt'", "'/usr/new/b.txt'",
                 id="path-outside"),
    pytest.param("raise OSError(f'cannot read {tmp_path / x.VALUE}')", "'a.txt'", "'b.txt'",
                 id="file-in-scratch"),
    pytest.param("raise OSError(os.path.join(tempfile.gettempdir(), x.VALUE))", "'old_file'",
                 "'new_file'", id="named-file-in-temp"),
    pytest.param("raise ValueError(f'line one\\nflags {x.VALUE}')", "'0x10'", "'0x20'",
                 id="hex-value-in-a-later-line"),
    pytest.param("raise RuntimeError('step failed') from ValueError(x.VALUE)", "1", "2", id="cause"),
    pytest.param("raise ExceptionGroup('two', [OSError(0), ValueError(x.VALUE)])", "1", "2", id="group"),
    pytest.param("raise ValueError('y' * 5000 + str(x.VALUE))", "1", "2", id="beyond-the-cut"),
])
def test_a_failure_that_changed_has_another_signature(tmp_path, monkeypatch, body, before, after):
    # covers: BO-2400a-4-v
    # angle: discrimination
    work = _project(tmp_path, monkeypatch, "g", body)
    red = _signature(tmp_path, work, verify_red_baseline, before)
    assert red != _signature(tmp_path, work, verify_green_and_coverage, after)
    # and the unchanged one is the same in both checks
    assert red == _signature(tmp_path, work, verify_green_and_coverage, before)


@pytest.mark.parametrize("body", [
    pytest.param("raise OSError(f'line one\\ncannot read {tmp_path / \"a b\" / \"x.txt\"}')", id="tmp-path"),
    pytest.param(  # a random name with a prefix is only told from a chosen one by its digit
        "made = (tempfile.mkdtemp(prefix='my_') for _ in range(99))\n"
        "mine = next(m for m in made if any(c.isdigit() for c in m[-8:]))\n"
        "raise OSError(f'line one\\n{tempfile.mkdtemp()}, {mine}/x')", id="own-temp-folders"),
    pytest.param("raise OSError(f'line one\\n{__file__!r} {object()!r}')", id="project-and-address"),
    pytest.param("raise OSError(f'line one\\n{dict(os.environ, NEW=str(tmp_path))[\"NEW\"]} {os.environ!r}')",
                 id="environment"),
])
def test_the_same_failure_in_another_project_folder_and_check_has_one_signature(
        tmp_path, monkeypatch, body):
    # covers: BO-2400a-4-v
    # angle: boundary
    """What differs per run stands in a later line, which only the hash holds."""
    found = {
        _signature(tmp_path, _project(tmp_path, monkeypatch, name, body), check, "0")
        for name, check in (("one", verify_red_baseline), ("a second", verify_green_and_coverage))}
    assert len(found) == 1, found
    assert len(found.pop()) < 80


def test_an_old_test_that_failed_in_the_red_check_has_its_entry(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: criterion
    work = _project(tmp_path, monkeypatch, "g", "assert x.VALUE == 1")
    _write(work / "x.py", "VALUE = 0\n")
    old = (work / "tests" / "test_x.py").read_text(encoding="utf-8")
    for args in (["add", "-A"], ["commit", "-q", "-m", "old"],
                 ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True)
    _write(work / "tests" / "test_new.py", old.replace("test_it", "test_new"))

    red, green = (check(ac_ids=[AC], test_root=work, ac_root=tmp_path / "ac")
                  for check in (verify_red_baseline, verify_green_and_coverage))

    assert red["gate_passed"] is True
    assert [entry["outcome"] for entry in red["preexisting"]] == ["FAILED"]
    assert {e["nodeid"] for e in red["errors"]} == {
        entry["nodeid"] for entry in (*red["red"], *red["preexisting"])}
    assert {e["signature"] for e in red["errors"]} == {e["signature"] for e in green["errors"]}
