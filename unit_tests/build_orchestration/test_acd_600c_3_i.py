"""
MODULE: unit_tests/build_orchestration/test_acd_600c_3_i.py
GOAL: ACD-600c-3-i -- a fast-lane run that stops after closing a parent leaves
    that parent as it was.
ARCHITECTURE: Scratch git repository; real claim, mark_done and release
    subprocesses; the real fast-lane-ship.js template under the engine harness.
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_3_helpers as h  # noqa: E402


@pytest.fixture
def base() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        yield Path(tmp).resolve()


def _closed_run(base: Path) -> tuple[h.Repo, bytes]:
    """Claim and mark the last leaf done; assert the parent closed. Return its old bytes."""
    base.mkdir(exist_ok=True)
    repo = h.Repo(base)
    repo.claim(h.LAST)
    before = repo.bytes_of(h.PARENT)
    proc, answer = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert h.closed_ids(answer) == [h.PARENT], answer
    assert repo.bytes_of(h.PARENT) != before
    return repo, before


def test_refused_commit_releases_claims_and_restores_through_the_lanes_own_commands(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: reachability
    repo = h.Repo(base)
    repo.claim(h.LAST)
    before = repo.bytes_of(h.PARENT)

    result = h.run_lane(repo, {"status": "error", "message": "hook refused"})
    mark_done = h.command_in(h.prompt_of(result, "fastlane-commit"), "mark_done")
    release = h.command_in(h.prompt_of(result, "release-on-commit-fail"), "release")

    proc, answer = repo.lane(*mark_done)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.PARENT) == "done", f"nothing was closed to restore: {answer}"
    proc, released = repo.lane(*release)

    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert [w for w in release if w.startswith("--")] == ["--ac-ids", "--ac-root"], release
    assert repo.work_status(h.LAST) == "todo", released
    assert repo.bytes_of(h.PARENT) == before, released


def test_release_after_a_closed_parent_restores_its_exact_bytes(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: real_artifact
    repo = h.Repo(base)
    text = repo.path(h.PARENT).read_bytes().replace(b"\r\n", b"\n")
    before = (b"# held before the run\n" + text).replace(b"\n", b"\r\n")
    repo.path(h.PARENT).write_bytes(before)
    repo.claim(h.LAST)
    repo.git("status", "--porcelain")
    files_before = repo.git_dir_files()

    proc, first = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert h.closed_ids(first) == [h.PARENT], first
    assert repo.bytes_of(h.PARENT) != before
    saved = repo.git_dir_files() - files_before
    assert saved, "the parent's bytes must be saved in the workspace's git directory"
    changed = {ln.split()[-1] for ln in repo.git("status", "--porcelain").splitlines()}
    assert changed == {repo.rel(h.PARENT), repo.rel(h.LAST)}, changed

    proc, second = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert h.closed_ids(second) == [h.PARENT], "a second try must still list the closed parent"
    proc, answer = repo.release()

    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.bytes_of(h.PARENT) == before
    assert answer["released"] == [h.LAST], answer
    assert answer["restored_parents"] == [h.PARENT], answer
    assert not saved & repo.git_dir_files(), "release must remove the saved file"


def test_saved_bytes_are_put_back_only_at_the_saved_commit_and_only_over_the_rollups_own_write(
    base: Path,
) -> None:
    # covers: ACD-600c-3-i
    # angle: discrimination
    # (a) the closed parent is committed before release
    repo, _ = _closed_run(base / "committed")
    repo.commit_all("fast-lane build")
    proc, answer = repo.release()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.PARENT) == "done", answer

    # (b) an unrelated commit moves HEAD while the parent is still uncommitted
    repo, _ = _closed_run(base / "moved")
    written = repo.bytes_of(h.PARENT)
    (repo.root / "other.txt").write_text("unrelated\n", encoding="utf-8")
    repo.git("add", "other.txt")
    repo.git("commit", "-q", "-m", "unrelated")
    proc, answer = repo.release()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.bytes_of(h.PARENT) == written, answer

    # (c) someone else edits the closed parent; HEAD stays the saved commit
    repo, _ = _closed_run(base / "edited")
    edited = repo.bytes_of(h.PARENT) + b"# edited by someone else\n"
    repo.path(h.PARENT).write_bytes(edited)
    proc, answer = repo.release()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.bytes_of(h.PARENT) == edited, answer
    assert answer["unrestored_parents"] == [h.PARENT], answer
    assert h.PARENT in proc.stderr, "the parent left alone must be named on stderr"

    # control: none of the three, so the parent is restored
    repo, before = _closed_run(base / "control")
    proc, answer = repo.release()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.bytes_of(h.PARENT) == before, answer


def test_no_parent_is_closed_when_its_bytes_cannot_be_saved(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: discrimination
    (base / "bare").mkdir()
    repo = h.Repo(base / "bare", git=False)
    assert repo.run(["git", "rev-parse", "--git-dir"]).returncode != 0, "must be outside git"
    repo.claim(h.LAST)
    before = repo.bytes_of(h.PARENT)

    proc, answer = repo.mark_done()

    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.LAST) == "done"
    assert repo.bytes_of(h.PARENT) == before, answer
    assert h.closed_ids(answer) == [], answer
    assert "git" in str(answer["parents"]["error"]).lower(), answer

    # Inside git, but the saved file cannot be written: a directory is in its place.
    (base / "blocked").mkdir()
    repo = h.Repo(base / "blocked")
    repo.claim(h.LAST)
    before = repo.bytes_of(h.PARENT)
    repo.save_file().mkdir()
    proc, answer = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.LAST) == "done"
    assert repo.bytes_of(h.PARENT) == before, answer
    assert h.closed_ids(answer) == [] and answer["parents"]["error"], answer
    _closed_run(base / "control")  # the same store inside git does close the parent


def test_halted_lane_result_lists_no_closed_parent(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: criterion
    repo = h.Repo(base)
    repo.claim(h.LAST)
    _, answer = repo.mark_done()
    assert h.closed_ids(answer) == [h.PARENT], answer

    result = h.run_lane(
        repo, {"status": "error", "message": "hook refused", "parents": answer["parents"]}
    )

    assert result.result["status"] == "blocked", result.result
    assert not result.result.get("closed_parents"), result.result


# Ends the process right after the climb wrote the parents, before anything is recorded.
_KILLED_AFTER_THE_CLIMB = """\
import parent_rollup
real = parent_rollup.roll_up
def killed(*args, **kwargs):
    real(*args, **kwargs)
    os._exit(9)
parent_rollup.roll_up = killed"""

_RESTORE_CANNOT_WRITE = """\
def refuse(path, data):
    raise PermissionError("in use")
rollup._replace_bytes = refuse"""


def test_a_run_killed_during_the_climb_can_still_be_undone(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: failure
    for retry in (False, True):
        folder = base / f"retry_{retry}"
        folder.mkdir()
        repo = h.Repo(folder)
        repo.claim(h.LAST)
        before = repo.bytes_of(h.PARENT)
        killed = repo.patched_lane(_KILLED_AFTER_THE_CLIMB, *repo.mark_done_args())
        assert killed.returncode == 9, (killed.stdout, killed.stderr)
        assert repo.work_status(h.PARENT) == "done", killed.stderr
        if retry:
            proc, answer = repo.mark_done()
            assert proc.returncode == 0, (proc.stdout, proc.stderr)
            assert h.closed_ids(answer) == [h.PARENT], answer

        proc, answer = repo.release()

        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert repo.bytes_of(h.PARENT) == before, f"retry={retry}: {answer}"
        assert answer["restored_parents"] == [h.PARENT], f"retry={retry}: {answer}"


def test_an_edit_between_two_mark_done_calls_survives_the_release(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: discrimination
    # (a) the first call leaves the parent open, because a sibling leaf is todo
    (base / "open").mkdir()
    repo = h.Repo(base / "open", open_leaf=h.EARLIER)
    repo.claim(h.LAST, h.EARLIER)
    proc, answer = repo.mark_done()
    assert proc.returncode == 0 and h.closed_ids(answer) == [], (answer, proc.stderr)
    edited = repo.bytes_of(h.PARENT) + b"# edited by someone else\n"
    repo.path(h.PARENT).write_bytes(edited)
    proc, answer = repo.mark_done(h.EARLIER)
    assert h.closed_ids(answer) == [h.PARENT], (answer, proc.stderr)
    proc, answer = repo.release()
    assert repo.bytes_of(h.PARENT) == edited, answer

    # (b) the parent was closed, then opened again and edited, and closed by a second call
    repo, before = _closed_run(base / "reopened")
    edited = before + b"# edited by someone else\n"
    repo.path(h.PARENT).write_bytes(edited)
    proc, answer = repo.mark_done()
    assert h.closed_ids(answer) == [h.PARENT], (answer, proc.stderr)
    proc, answer = repo.release()
    assert repo.bytes_of(h.PARENT) == edited, answer


def test_a_git_failure_during_release_is_reported(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: failure
    repo, _ = _closed_run(base / "git_fails")
    patch = """\
def broken(ac_root, *args):
    raise OSError("git rev-parse timed out")
rollup._git = broken"""
    proc = repo.patched_lane(patch, *repo.release_args())
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    answer = json.loads(proc.stdout.strip().splitlines()[-1])
    assert "timed out" in str(answer["restore_error"]), answer
    assert "timed out" in proc.stderr
    assert repo.save_file().exists()


def test_a_failed_restore_keeps_the_saved_bytes_for_the_next_release(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: failure
    repo, before = _closed_run(base / "locked")
    proc = repo.patched_lane(_RESTORE_CANNOT_WRITE, *repo.release_args())
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    answer = json.loads(proc.stdout.strip().splitlines()[-1])
    assert answer["unrestored_parents"] == [h.PARENT], answer
    assert h.PARENT in proc.stderr

    proc, answer = repo.release()
    assert answer["restored_parents"] == [h.PARENT], (answer, proc.stderr)
    assert repo.bytes_of(h.PARENT) == before
    assert not repo.save_file().exists()


def test_an_unusable_saved_file_is_reported_and_kept(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: failure
    repo, _ = _closed_run(base / "broken")
    for content in (b"{broken", b"[]", b'{"head": "x", "parents": []}'):
        repo.save_file().write_bytes(content)
        proc, answer = repo.release()
        assert proc.returncode == 0, (content, proc.stdout, proc.stderr)
        assert repo.save_file().name in str(answer["restore_error"]), answer
        assert repo.save_file().name in proc.stderr, (content, proc.stderr)
        assert repo.save_file().read_bytes() == content


def test_halted_lane_result_names_a_parent_that_was_not_put_back(base: Path) -> None:
    # covers: ACD-600c-3-i
    # angle: criterion
    repo = h.Repo(base)
    refused = {"status": "error", "message": "hook refused"}

    stuck = h.run_lane(repo, refused, {"released": [h.LAST], "unrestored_parents": [h.PARENT]})
    clean = h.run_lane(repo, refused, {"released": [h.LAST], "unrestored_parents": []})

    assert "unrestored_parents" in h.prompt_of(stuck, "release-on-commit-fail")
    assert stuck.result["unrestored_parents"] == [h.PARENT], stuck.result
    assert h.PARENT in stuck.result["message"], stuck.result
    unknown = h.run_lane(repo, refused, {"released": [h.LAST], "restore_error": "cannot use x.json"})
    assert "restore_error" in h.prompt_of(unknown, "release-on-commit-fail")
    assert unknown.result["restore_error"] == "cannot use x.json", unknown.result
    assert "cannot use x.json" in unknown.result["message"], unknown.result
    assert not clean.result.get("unrestored_parents"), clean.result
    assert not clean.result.get("restore_error"), clean.result
    assert "not put back" not in clean.result["message"], clean.result
