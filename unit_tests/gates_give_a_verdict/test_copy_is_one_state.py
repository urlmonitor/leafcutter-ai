"""
MODULE: unit_tests/gates_give_a_verdict/test_copy_is_one_state.py
GOAL: The wrong-version check judges one state of the work: what the workspace does after
    the copy was taken changes neither the changed-file list nor "the fix undone", and a
    file that cannot be copied stops the check instead of leaving a partial copy.
BUSINESS CONTEXT: A commit or a revert in the workspace during a run turned "the fix
    undone" into a skipped or narrower control, which does not block. A gate gives a
    verdict, and never a false one (DK-900b-1).
ARCHITECTURE: The runner is driven through its CLI. The concurrent change is made by the
    sandbox's own conftest.py when the first pytest session starts, so it always lands
    after the copy. The unreadable file is an audit hook in a sitecustomize.py, which
    works on Windows and Linux without file modes.
    The same-second edit sets the file and index times explicitly, never by timing.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1x_fixtures as x

_OLD, _NEW = b"VALUE = 1\n", b"VALUE = 2\n"
_UNREADABLE = "unreadable_notes.dat"
_CONFTEST = """import subprocess
from pathlib import Path

WORK = Path({work!r})
DONE = Path({done!r})


def pytest_sessionstart(session):
    if not DONE.exists():
        {action}
        DONE.write_bytes(b"done")
"""
_FAULT = """import os
import sys


def _deny(event, args):
    if event in ("open", "shutil.copyfile", "_winapi.CopyFile2") and args and isinstance(args[0], (str, os.PathLike)):
        if os.path.basename(os.fspath(args[0])) == {name!r}:
            with open({fired!r}, "w") as marker:
                marker.write(event)
            raise PermissionError(13, "Permission denied", os.fspath(args[0]))


sys.addaudithook(_deny)
"""


def _work_with_fix(root: Path, names: tuple[str, ...], on_first_run: str | None = None) -> x.XSandbox:
    """A workspace whose uncommitted work changes each file of *names*, one discrimination test per file."""
    work, _ = gitfx.make_worktree(root, {"README.md": "sandbox\n"})
    for name in names:
        (work / f"{name}.py").write_bytes(_OLD)
    body = "from pathlib import Path\n\nROOT = Path(__file__).resolve().parent.parent\n"
    for name in names:
        body += (f"\n\ndef test_{name}_is_fixed():\n    # covers: {x.AC_ID}\n"
                 f"    assert (ROOT / '{name}.py').read_bytes() == {_NEW!r}\n")
    (work / "tests").mkdir()
    (work / "tests" / "test_fix.py").write_bytes(body.encode("utf-8"))
    if on_first_run is not None:
        conftest = _CONFTEST.format(work=str(work), done=str(root / "workspace-changed"), action=on_first_run)
        (work / "conftest.py").write_bytes(conftest.encode("utf-8"))
    base = gitfx.commit_all(work, "base")
    for name in names:
        (work / f"{name}.py").write_bytes(_NEW)
    spec = [{"name": f"test_{name}_is_fixed", "angle": "discrimination"} for name in names]
    gitfx.write_ac_yaml(root / "ac_store", x.AC_ID, spec)
    return x.XSandbox(root, work, root / "ac_store", False, base)


def _fix_undone(verdict: dict) -> dict[str, str]:
    """``{test name: result}`` of the rows of "the fix undone"."""
    return {r["test"].rpartition("::")[2]: r["result"] for r in verdict["results"] if r["wrong_version"] == "the fix undone"}


def _changed_now(work: Path) -> list[str]:
    return gitfx.run_git(["diff", "--name-only", "HEAD"], cwd=work).split()


def test_a_commit_after_the_copy_does_not_skip_the_fix_undone(tmp_path: Path):
    # covers: DK-900b-1
    # angle: discrimination
    sb = _work_with_fix(tmp_path, ("a",), 'subprocess.run(["git", "commit", "-qam", "concurrent"], cwd=WORK, check=True)')

    _, verdict = x.run_runner(sb, x.hand_manifest(sb, {}), base_ref="HEAD")

    assert (tmp_path / "workspace-changed").exists() and _changed_now(sb.work) == [], "the commit never happened"
    assert _fix_undone(verdict) == {"test_a_is_fixed": "caught"}, verdict["results"]
    assert verdict["gate_passed"] is True, verdict


def test_a_file_reverted_after_the_copy_is_still_undone(tmp_path: Path):
    # covers: DK-900b-1
    # angle: discrimination
    sb = _work_with_fix(tmp_path, ("a", "b"), f'(WORK / "b.py").write_bytes({_OLD!r})')

    _, verdict = x.run_runner(sb, x.hand_manifest(sb, {}), base_ref="HEAD")

    assert (tmp_path / "workspace-changed").exists() and _changed_now(sb.work) == ["a.py"], "the revert never happened"
    assert _fix_undone(verdict) == {"test_a_is_fixed": "caught", "test_b_is_fixed": "caught"}, verdict["results"]
    assert verdict["gate_passed"] is True, verdict


def test_a_file_that_cannot_be_read_stops_the_check_and_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # covers: DK-900b-1
    # angle: failure
    sb = _work_with_fix(tmp_path, ("a",))
    (sb.work / _UNREADABLE).write_bytes(b"no test needs this file, so only the copy step can miss it\n")
    fired, fault = tmp_path / "fault-fired", tmp_path / "fault"
    fault.mkdir()
    (fault / "sitecustomize.py").write_bytes(_FAULT.format(name=_UNREADABLE, fired=str(fired)).encode("utf-8"))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(fault), os.environ.get("PYTHONPATH")])))

    proc, verdict = x.run_runner(sb, x.hand_manifest(sb, {}), base_ref="HEAD")

    assert fired.exists(), "the runner never tried to read the file, so nothing was proven"
    assert proc.returncode != 0 and verdict["gate_passed"] is False, verdict
    assert {r["result"] for r in verdict["results"]} == {"not_run"}, verdict["results"]
    assert _UNREADABLE in verdict["reason"], verdict["reason"]


def test_a_same_size_edit_in_the_second_of_the_index_is_still_undone(tmp_path: Path):
    # covers: DK-900b-1
    # angle: discrimination
    sb = _work_with_fix(tmp_path, ("a",))
    source, moment = sb.work / "a.py", 1_700_000_000 * 10**9
    index = sb.work / gitfx.run_git(["rev-parse", "--git-path", "index"], cwd=sb.work).strip()
    source.write_bytes(_OLD)
    os.utime(source, ns=(moment, moment))
    gitfx.run_git(["add", "a.py"], cwd=sb.work)  # the index records the old content with this time
    source.write_bytes(_NEW)
    os.utime(source, ns=(moment, moment))  # same size, same time: only the content differs
    os.utime(index, ns=(moment, moment))  # written in that same second, so git must read the content

    _, verdict = x.run_runner(sb, x.hand_manifest(sb, {}), base_ref="HEAD")

    assert index.stat().st_mtime_ns == moment, "the workspace index was rewritten, so the timing proved nothing"
    assert _changed_now(sb.work) == ["a.py"], "git in the workspace does not see the edit"
    assert _fix_undone(verdict) == {"test_a_is_fixed": "caught"}, verdict["results"]
    assert verdict["gate_passed"] is True, verdict
