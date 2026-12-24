"""
MODULE: scripts/build_orchestration/_fl_parent_rollup.py
GOAL: Close the finished parents of what a fast-lane run marked done, and put
    them back when the run releases its claims without a commit
    (ACD-600c-3, ACD-600c-3-i).
BUSINESS CONTEXT: A parent must reach main together with its last child. A run
    that stops before its commit must not leave a parent done over a child that
    is todo again.
ARCHITECTURE: Called by the mark_done and release subcommands of fast_lane.py.
    Judging and closing stay in scripts/ac_store/parent_rollup.py. The exact
    bytes of every parent the climb can reach are saved, with the HEAD commit,
    in one file in the workspace's own git directory, which is never part of a
    commit. Nothing here raises: a failure is named in the answer and on stderr
    and never changes the run's exit code.

DOC_LINKS:
  - docs/architecture/diagrams/c3-fast-lane-build-loop-sequence.md
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_LOG = logging.getLogger(__name__)

_SAVE_NAME = "leafcutter-parent-rollup.json"


def _git(ac_root: Path, *args: str) -> str:
    """Return the stripped stdout of one ``git rev-parse`` call in *ac_root*.

    Args:
        ac_root: A directory inside the workspace.
        *args: Arguments after ``rev-parse``.

    Returns:
        What git printed.

    Raises:
        OSError: git cannot be run or refused (no repository, no commit).
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(ac_root), "rev-parse", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=True, timeout=60, env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.CalledProcessError as exc:
        raise OSError(f"git rev-parse {' '.join(args)} failed: {exc.stderr.strip()}") from exc
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"git rev-parse {' '.join(args)} timed out") from exc
    return proc.stdout.strip()


def _replace_bytes(path: Path, data: bytes) -> None:
    """Replace *path* in one step, so a reader never sees half a file.

    Args:
        path: The file to write.
        data: Its new content.

    Raises:
        OSError: The file cannot be written.
    """
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _encode(data: bytes) -> str:
    """Return *data* as text that JSON can hold."""
    return base64.b64encode(data).decode("ascii")


def _load(save_path: Path, head: str) -> dict:
    """Read what an earlier call of this run saved at the same commit.

    Args:
        save_path: The saved file.
        head: The commit HEAD points to now.

    Returns:
        The saved state, or an empty one when there is none for *head*.

    Raises:
        OSError: The file exists and cannot be read.
        ValueError: The file is not valid JSON.
    """
    if save_path.is_file():
        state = json.loads(save_path.read_bytes())
        if state.get("head") == head:
            return state
    return {"head": head, "parents": {}, "closed": []}


def _store(save_path: Path, state: dict) -> None:
    """Write the saved state.

    Args:
        save_path: The saved file.
        state: ``{head, parents, closed}``.

    Raises:
        OSError: The file cannot be written.
    """
    _replace_bytes(save_path, json.dumps(state).encode("utf-8"))


def _expected_write(before: bytes) -> str | None:
    """Return what the roll-up will write over a parent, encoded like the saved bytes.

    Saved ahead of the climb, so a run killed in the middle can still be undone.

    Args:
        before: The parent's record as it is now.

    Returns:
        The record closed by the writer's own rule, or ``None`` when the writer
        would refuse it.
    """
    import mark_ac_done  # noqa: PLC0415 — see roll_up_parents
    import yaml  # noqa: PLC0415

    try:
        return _encode(mark_ac_done.updated_record(before.decode("utf-8"), "done").encode("utf-8"))
    except (ValueError, yaml.YAMLError) as exc:
        _LOG.warning("a parent record cannot be written: %s", exc)
        return None


def _still_closed(state: dict, ac_root: Path) -> list[dict]:
    """Name the parents closed earlier in this run that still hold that write.

    A run killed during the climb closed parents without listing them; they are
    recognised by the bytes the roll-up was going to write.

    Args:
        state: The saved state.
        ac_root: The AC store directory.

    Returns:
        Their ``closed`` entries.

    Raises:
        OSError: A record cannot be read.
    """
    listed = {entry["id"]: entry for entry in state["closed"]}
    return [
        listed.get(ac_id) or {"id": ac_id, "path": saved["path"], "status": None, "outcome": "closed"}
        for ac_id, saved in state["parents"].items()
        if saved["after"] != saved["before"]
        and _encode((ac_root / saved["path"]).read_bytes()) == saved["after"]
    ]


def _save_reachable(finished: list[str], run, state: dict) -> None:
    """Add the bytes of every parent the climb can reach; bytes saved first stay.

    They are replaced only when someone else changed the still open parent since:
    putting the older bytes back would undo that change.

    Args:
        finished: The records the climb starts from.
        run: The ProofRun of this roll-up.
        state: The saved state, filled in place.

    Raises:
        OSError: A record cannot be read.
    """
    import parent_rollup  # noqa: PLC0415 — see roll_up_parents

    order = parent_rollup._climb_order(finished, parent_rollup._parents_of(run), run)[0]
    for ac_id in order:
        path = run.paths.get(ac_id)
        if path is None or ac_id in finished:
            continue
        before = path.read_bytes()
        saved = state["parents"].get(ac_id)
        if saved and (
            _encode(before) in (saved["before"], saved["after"])
            or (run.data(path) or {}).get("work_status") == "done"
        ):
            continue
        state["parents"][ac_id] = {
            "path": path.relative_to(run.ac_root).as_posix(),
            "before": _encode(before),
            "after": _expected_write(before),
        }


def _close(finished: list[str], ac_root: Path, test_root: Path, answer: dict) -> None:
    """Save the reachable parents, close what qualifies and fill *answer*.

    Args:
        finished: The ids this call marked done.
        ac_root: The AC store directory.
        test_root: The test tree scanned for covers tags.
        answer: ``{closed, not_closed, error}``, filled in place.

    Raises:
        OSError: git, the store or the saved file cannot be used; no parent is
            closed when this happens before the climb.
    """
    import parent_rollup  # noqa: PLC0415 — a missing module is named in error

    save_path = Path(_git(ac_root, "--absolute-git-dir")) / _SAVE_NAME
    state = _load(save_path, _git(ac_root, "HEAD"))
    earlier = _still_closed(state, ac_root)
    answer["closed"] = list(earlier)
    # Through parent_rollup: _proof_run.py is no sibling of this file (BP-900h-4).
    run = parent_rollup.ProofRun(ac_root=ac_root, test_root=test_root)
    _save_reachable(finished, run, state)
    _store(save_path, state)
    try:
        rolled = parent_rollup.roll_up(finished, ac_root=ac_root, test_root=test_root, proof_run=run)
    except Exception as exc:
        # Parents closed before the failure stay closed; record them, then report it.
        rolled = getattr(exc, "partial_answer", {"closed": [], "not_closed": []})
        rolled["error"] = f"{type(exc).__name__}: {exc}"
        _LOG.exception("parent roll-up stopped")
    for entry in rolled["closed"]:
        saved = state["parents"][entry["id"]]
        saved["after"] = _encode((ac_root / entry["path"]).read_bytes())
    named = {entry["id"] for entry in rolled["closed"]}
    state["closed"] = [e for e in earlier if e["id"] not in named] + rolled["closed"]
    answer["closed"] = state["closed"]
    named |= {entry["id"] for entry in earlier}
    answer["not_closed"] = [e for e in rolled["not_closed"] if e["id"] not in named]
    answer["error"] = rolled["error"]
    _store(save_path, state)


def roll_up_parents(finished: list[str], *, ac_root: Path, test_root: Path) -> dict:
    """Close the finished parents above the records this run marked done.

    Args:
        finished: The ids this call of mark_done marked done.
        ac_root: The AC store directory.
        test_root: The test tree scanned for covers tags.

    Returns:
        ``{closed, not_closed, error}``; ``error`` is a str when the roll-up
        could not run or did not finish, else ``None``.
    """
    answer: dict = {"closed": [], "not_closed": [], "error": None}
    try:
        # stdout carries the caller's JSON only.
        with contextlib.redirect_stdout(sys.stderr):
            _close(finished, ac_root.resolve(), test_root.resolve(), answer)
    except Exception as exc:
        # The roll-up boundary: whatever failed, the build itself goes on.
        answer["error"] = f"{type(exc).__name__}: {exc}"
        _LOG.exception("parent roll-up failed")
    return answer


def _restore_one(path: Path, saved: dict, same_commit: bool) -> bool | None:
    """Put one parent back when the roll-up's write is still what it holds.

    Args:
        path: The parent's record file.
        saved: Its saved ``before`` and ``after`` bytes.
        same_commit: HEAD is still the commit the bytes were saved at.

    Returns:
        ``True`` restored, ``False`` left alone although changed, ``None`` when
        it already holds its saved bytes.

    Raises:
        OSError: The record cannot be read or replaced.
    """
    current = _encode(path.read_bytes())
    if current == saved["before"]:
        return None
    if not same_commit or current != saved["after"]:
        return False
    _replace_bytes(path, base64.b64decode(saved["before"]))
    return True


def restore_parents(*, ac_root: Path) -> dict:
    """Undo the roll-up of a run that releases its claims, and drop the saved file.

    The saved file stays when it cannot be used or a write failed: it holds the
    only copy of the bytes, and the next release tries again.

    Args:
        ac_root: The AC store directory.

    Returns:
        ``{restored_parents, unrestored_parents, restore_error}``; ``restore_error``
        is a str when it is not known which parents had to be put back, else ``None``.
    """
    answer: dict = {"restored_parents": [], "unrestored_parents": [], "restore_error": None}

    def unknown(cause: str) -> dict:
        answer["restore_error"] = f"closed parents were not put back: {cause}"
        print(f"[fast-lane] {answer['restore_error']}", file=sys.stderr)
        return answer

    try:
        git_dir = Path(_git(ac_root, "--absolute-git-dir"))
    except OSError as exc:
        if "not a git repository" not in str(exc):
            return unknown(str(exc))
        # Outside a repository nothing can have been saved, so nothing was closed.
        _LOG.warning("no parents to restore: %s", exc)
        return answer
    save_path = git_dir / _SAVE_NAME
    if not save_path.is_file():
        return answer
    try:
        state = json.loads(save_path.read_bytes())
        same_commit = _git(ac_root, "HEAD") == state["head"]
        parents = state["parents"]
        entries = [(ac_id, saved, ac_root / saved["path"]) for ac_id, saved in parents.items()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return unknown(f"cannot use {save_path}: {type(exc).__name__}: {exc}")
    failed = False
    for ac_id, saved, path in entries:
        try:
            restored = _restore_one(path, saved, same_commit)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _LOG.warning("cannot restore %s: %s", ac_id, exc)
            restored, failed = False, True
        if restored:
            answer["restored_parents"].append(ac_id)
        elif restored is False:
            answer["unrestored_parents"].append(ac_id)
            print(f"[fast-lane] parent {ac_id} was not put back", file=sys.stderr)
    if failed:
        return answer
    try:
        save_path.unlink()
    except OSError as exc:
        _LOG.warning("cannot remove %s: %s", save_path, exc)
    return answer


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 15:30 [python-coder]: Created the fast-lane parent roll-up and its
#   restore (ACD-600c-3, -3-i). Bytes are saved rather than using git checkout,
#   because a parent can hold an uncommitted change from before the run.
#   (#TICKETLESS reason=acd-600c-3-ac-driven-no-ticket-file)
# - 2026-12-24 20:00 [python-coder]: Review fix: the bytes the roll-up will write are
#   saved ahead of the climb, so a killed run can be undone; the saved file stays
#   when a restore failed. (#TICKETLESS reason=acd-600c-3-review-fix)
# - 2026-12-24 21:00 [python-coder]: Second review fix: an edit made to an open parent
#   between two mark_done calls becomes the bytes to put back; release answers
#   restore_error. (#TICKETLESS reason=acd-600c-3-second-review-fix)
# ====================================================================
