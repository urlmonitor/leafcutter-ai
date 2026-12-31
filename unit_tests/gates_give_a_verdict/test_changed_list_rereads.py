"""
MODULE: unit_tests/gates_give_a_verdict/test_changed_list_rereads.py
GOAL: The wrong-version check lists the work's changed files without git reading every
    unchanged file again (RED), and the list stays what it is today (guard rail).
BUSINESS CONTEXT: The throwaway copy takes over the workspace's git index. Its stat
    data belongs to the workspace's files, so git compared every file by content and
    the listing ran over its time limit. The files git reads are counted through a clean
    filter in git's own trace, never the time.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1x_fixtures as x

_MARK = "leafcutter-read-mark"
_LISTING = ("diff", "diff-index", "diff-files")


def _count_reads(sb: x.XSandbox, root: Path) -> None:
    """Make git name each file it reads; the setting lives outside the tree, so no file changes."""
    attributes = root / "attributes"
    attributes.write_bytes(b"* filter=readmark\n")
    gitfx.run_git(["config", "core.attributesFile", attributes.as_posix()], cwd=sb.work)
    gitfx.run_git(["config", "filter.readmark.clean", f": {_MARK} %f; cat"], cwd=sb.work)


def _settle_index(work: Path) -> None:
    """Give the workspace a fresh index, and let the clock pass the second its files were made in."""
    past = time.time() - 3600
    for path in work.rglob("*"):
        if path.is_file() and ".git" not in path.relative_to(work).parts:
            os.utime(path, (past, past))
    gitfx.run_git(["status", "--porcelain"], cwd=work)  # status writes the refreshed index
    time.sleep(1.1)  # Windows compares creation times in whole seconds


def _reads(trace: Path) -> tuple[set[str], set[str]]:
    """``(files read while listing changes, files read by any git command)`` from the trace."""
    events = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
    listing = {e["sid"] for e in events if e.get("event") == "start"
               and "--name-status" in e["argv"] and any(c in e["argv"] for c in _LISTING)}
    during, anywhere = set(), set()
    for event in events:
        if event.get("event") != "child_start":
            continue
        found = re.search(rf"{_MARK} '?([^';]+)'?;", " ".join(event.get("argv", [])))
        if found:
            anywhere.add(found.group(1))
            if event["sid"] in listing:
                during.add(found.group(1))
    return during, anywhere


def test_listing_the_changed_files_reads_no_unchanged_file(tmp_path: Path):
    # covers: DK-900b-1
    # covers: TQ-500g-1-x
    # covers: TQ-500g-1-xxvii
    # angle: discrimination
    sb = x.build(tmp_path)
    _count_reads(sb, tmp_path)
    _settle_index(sb.work)
    manifest, trace = x.full_manifest(sb), tmp_path / "trace.jsonl"
    proc, verdict = x.run_runner(sb, manifest, trace=trace)
    assert proc.returncode == 0 and verdict["gate_passed"] is True, verdict
    during, anywhere = _reads(trace)
    assert x.TEST_FILE in anywhere, "the read counter saw nothing, so the test proves nothing"
    changed = {x.TEST_FILE, "refresh_config.py", "legacy_refresh.py", "retry_policy.py"}
    assert sorted(during - changed) == [], "git read unchanged files again while listing the changes"


_PROBE_FILES = ("unstaged.py", "staged.py", "removed.py", "old_name.py", "untouched.py")
_UNDONE_TESTS = {
    "test_unstaged_change_is_there": "read('unstaged.py') == 'VALUE = 2\\n'",
    "test_staged_change_is_there": "read('staged.py') == 'VALUE = 2\\n'",
    "test_removed_file_is_gone": "not (ROOT / 'removed.py').exists()",
    "test_renamed_file_left_its_old_name": "not (ROOT / 'old_name.py').exists()",
}
_HEADER = ("import runpy\nfrom pathlib import Path\n\nROOT = Path(__file__).resolve().parent.parent\n\n\n"
           "def read(name):\n    return (ROOT / name).read_bytes().decode('utf-8')\n\n\n")
_IN_SCOPE = ("unstaged.py", "staged.py", "staged_new.py", "untracked_new.py", "new_name.py")
_NOT_IN_SCOPE = ("untouched.py",)


def test_the_changed_list_holds_staged_unstaged_new_deleted_and_renamed_files(tmp_path: Path):
    # covers: TQ-500g-1-x
    # covers: TQ-500g-1-xxvii
    # angle: boundary
    work, _ = gitfx.make_worktree(tmp_path, {"README.md": "sandbox\n"})
    for name in _PROBE_FILES:
        body = "NAME = 'a file long enough for git to see the rename'\nVALUE = 1\n" if name == "old_name.py" else "VALUE = 1\n"
        (work / name).write_bytes(body.encode("utf-8"))
    base = gitfx.commit_all(work, "base")
    (work / "unstaged.py").write_bytes(b"VALUE = 2\n")
    (work / "staged.py").write_bytes(b"VALUE = 2\n")
    (work / "staged_new.py").write_bytes(b"VALUE = 1\n")
    gitfx.run_git(["add", "staged.py", "staged_new.py"], cwd=work)
    (work / "untracked_new.py").write_bytes(b"VALUE = 1\n")
    (work / "removed.py").unlink()
    gitfx.run_git(["mv", "old_name.py", "new_name.py"], cwd=work)

    probes = {f"alter {name}": name for name in (*_IN_SCOPE, *_NOT_IN_SCOPE)}
    body = "".join(f"def {name}():\n    # covers: {x.AC_ID}\n    assert {check}\n\n\n" for name, check in _UNDONE_TESTS.items())
    body += (f"def test_probe():\n    # covers: {x.AC_ID}\n"  # runs every probe file, so an alteration is reached
             f"    for name in {(*_IN_SCOPE, *_NOT_IN_SCOPE)!r}:\n"
             "        assert runpy.run_path(str(ROOT / name))['VALUE'] in (1, 2), name\n")
    (work / "tests").mkdir()
    (work / "tests" / "test_changes.py").write_bytes((_HEADER + body).encode("utf-8"))
    spec: list[dict[str, object]] = [{"name": name, "angle": "discrimination"} for name in _UNDONE_TESTS]
    spec.append({"name": "test_probe", "must_catch": list(probes)})
    gitfx.write_ac_yaml(tmp_path / "ac_store", x.AC_ID, spec)
    sb = x.XSandbox(tmp_path, work, tmp_path / "ac_store", False, base)
    manifest = x.hand_manifest(sb, {wv: [(rel, "VALUE = ", "VALUE = 9")] for wv, rel in probes.items()})

    _, verdict = x.run_runner(sb, manifest)
    rows = verdict["results"]
    undone = {r["test"].rpartition("::")[2]: r["result"] for r in rows if r["wrong_version"] == "the fix undone"}
    assert undone == dict.fromkeys(_UNDONE_TESTS, "caught"), rows
    refused = {probes[r["wrong_version"]] for r in rows
               if r["wrong_version"] in probes and "is not in scope" in r["detail"]}
    assert refused == set(_NOT_IN_SCOPE), rows
    run = {probes[r["wrong_version"]] for r in rows if r["wrong_version"] in probes and r["result"] == "caught"}
    assert run == set(_IN_SCOPE), rows
