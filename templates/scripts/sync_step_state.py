#!/usr/bin/env python3
"""
MODULE: sync_step_state
GOAL: Read the repository state the catch-up step must judge before and between merges: which
    merge in progress is the step's own (a continuation), whether a foreign merge, rebase or
    cherry-pick is running, which tracked changes are outside the merge, which paths are still
    unmerged and which staged resolutions still hold conflict markers.
BUSINESS CONTEXT: BO-4500d-4: the conflict resolver works from git's live conflict list, so the
    step leaves its merge in progress and a second call must recognise it as its own without ever
    treating a foreign merge, or a stale record of an aborted one, as a continuation (the record
    names the merged commit and is compared with MERGE_HEAD).
ARCHITECTURE: Stdlib only. The continuation record is one small JSON file in the git directory
    (never in the work tree). Reads are plain file reads plus ls-files / status; nothing here
    changes the repository except writing or removing that record.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-4]: Created.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from sync_step_git import Git, Refuse, quote

RECORD_NAME = "leafcutter_sync_step.json"
_UNMERGED = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}
_OPEN = re.compile(rb"^<{7} ", re.M)
_CLOSE = re.compile(rb"^>{7} ", re.M)


def _read_text(path: Path) -> str | None:
    """File text stripped, or None when the file does not exist."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except OSError as exc:
        print(f"[sync_with_main] could not read {path}: {exc}", file=sys.stderr)
        return None


def merge_head(gitdir: str) -> str | None:
    """The commit being merged (MERGE_HEAD), or None when no merge is in progress."""
    return _read_text(Path(gitdir) / "MERGE_HEAD")


def read_record(gitdir: str) -> dict | None:
    """The step's continuation record, or None when absent or unreadable."""
    text = _read_text(Path(gitdir) / RECORD_NAME)
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError as exc:
        print(f"[sync_with_main] continuation record ignored (not JSON): {exc}", file=sys.stderr)
        return None
    return data if isinstance(data, dict) else None


def write_record(gitdir: str, merged: str, head: str, conflicted: list[str]) -> None:
    """Record the merge the step has just started so a second call can continue it."""
    body = json.dumps({"merge_head": merged, "head": head, "conflicted_files": conflicted})
    try:
        (Path(gitdir) / RECORD_NAME).write_text(body, encoding="utf-8")
    except OSError as exc:
        raise Refuse("step_vcs_error", f"The continuation record could not be written: {exc}") from exc


def remove_record(gitdir: str) -> None:
    """Delete the continuation record once its merge is recorded."""
    try:
        (Path(gitdir) / RECORD_NAME).unlink(missing_ok=True)
    except OSError as exc:
        print(f"[sync_with_main] continuation record could not be removed: {exc}", file=sys.stderr)


def is_own_merge(gitdir: str, head: str) -> bool:
    """True when the merge in progress is the one the step started (record matches MERGE_HEAD and HEAD)."""
    merging, record = merge_head(gitdir), read_record(gitdir)
    return bool(merging and record and record.get("merge_head") == merging and record.get("head") == head)


def foreign_operation(gitdir: str, head: str) -> str | None:
    """Words naming a rebase, cherry-pick, revert, patch application or foreign merge in progress."""
    base = Path(gitdir)
    if (base / "rebase-merge").is_dir() or (base / "rebase-apply").is_dir():
        what = "a patch application" if (base / "rebase-apply" / "applying").exists() else "a rebase"
        return f"{what} is in progress that the catch-up step did not start"
    for marker, name in (("CHERRY_PICK_HEAD", "a cherry-pick"), ("REVERT_HEAD", "a revert")):
        if (base / marker).exists():
            return f"{name} is in progress that the catch-up step did not start"
    merging = merge_head(gitdir)
    if merging and not is_own_merge(gitdir, head):
        return f"a merge of commit {merging} is in progress that the catch-up step did not start"
    return None


def _status(git: Git) -> list[tuple[str, str]]:
    """(XY, path) for every tracked change in the work tree, unmerged entries included."""
    res = git.run("status", "--porcelain=v1", "-z", "--untracked-files=no", "--no-renames")
    if res.rc != 0:
        raise Refuse("step_vcs_error", f"git status failed: {quote(res.err)}")
    return [(entry[:2], entry[3:]) for entry in res.out.split("\0") if len(entry) > 3]


def outside_merge_changes(git: Git, continuation: bool) -> list[str]:
    """Paths with changes the catch-up may not carry: any tracked change first time, unstaged ones on a continuation."""
    found = []
    for code, path in _status(git):
        if code in _UNMERGED:
            continue
        if not continuation or code[1] != " ":
            found.append(path)
    return found


def unmerged_paths(git: Git) -> list[str]:
    """Paths on git's own unmerged list, sorted."""
    res = git.run("ls-files", "-u", "-z")
    if res.rc != 0:
        raise Refuse("step_vcs_error", f"git ls-files failed: {quote(res.err)}")
    paths = {record.split("\t", 1)[1] for record in res.out.split("\0") if "\t" in record}
    return sorted(paths)


def marker_files(git: Git, candidates: list[str]) -> list[str]:
    """Staged files among *candidates* that still hold conflict markers (an opening and a closing line)."""
    if not candidates:
        return []
    specs = [f":0:{path}" for path in candidates]
    rc, out, err = git.run_bytes("cat-file", "--batch", data=("\n".join(specs) + "\n").encode("utf-8", "surrogateescape"))
    if rc != 0:
        raise Refuse("step_vcs_error", f"git cat-file failed: {quote(err)}")
    holding, pos = [], 0
    for path in candidates:
        end = out.index(b"\n", pos)
        header = out[pos:end].split(b" ")
        pos = end + 1
        if header[-1] == b"missing":
            continue
        size = int(header[2])
        blob = out[pos:pos + size]
        pos += size + 1
        if b"\0" not in blob and _OPEN.search(blob) and _CLOSE.search(blob):
            holding.append(path)
    return holding
