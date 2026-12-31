"""
MODULE: kernel.graphs.build_run.file_choice.measure
GOAL: Say how many of the files past pull requests changed the file search would have proposed.
BUSINESS CONTEXT: DK-900b-6-i. The search is good enough at 85 % or more; without this command
    nobody could check that, or see a later change make it worse.
ARCHITECTURE: A case is a merge on the first-parent line that finished one to five requirements.
    Each is searched at the merge's first parent, so nothing the merge brought can help.
    python -m kernel.graphs.build_run.file_choice.measure --repo W --end SHA --since DATE
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
import json
from pathlib import Path, PurePosixPath
import sys
from typing import NamedTuple

from kernel.graphs.build_run.file_choice.git_read import (
    BlobReader,
    GitReadError,
    commit_of,
    run_git,
    top_folder,
)
from kernel.graphs.build_run.file_choice.record import UnreadableRecordError, parse_record
from kernel.graphs.build_run.file_choice.search import LIMIT, propose_at
from kernel.graphs.build_run.file_choice.snapshot import (
    RECORD_DIR,
    BlobCache,
    is_proposable,
    load_snapshot,
)

_LEVELS = ("L2", "L3")
_MOST_REQUIREMENTS, _MOST_FILES = 5, 20


class Change(NamedTuple):
    """One file a merge changed; a sha of zeros means the file was not there."""

    before: str
    after: str
    status: str
    path: str


class WrongDateError(ValueError):
    """The start of the range is no date."""


class Case(NamedTuple):
    """One replayed merge: the files it changed and those that were not proposed.

    unreadable says why the merge could not be judged; it then counts only as skipped.
    """

    merge: str
    requirements: list[str]
    changed: list[str]
    missed: list[str]
    unreadable: str = ""


def _start(since: str) -> str:
    """The first moment of the range; a date alone means midnight UTC."""
    # git takes any word for a date, and fills a bare date up with the present time of day.
    try:
        start = datetime.fromisoformat(since)
    except ValueError as exc:
        message = f"there is no date '{since}'; write it like 2026-09-21"
        raise WrongDateError(message) from exc
    return (start if start.tzinfo else start.replace(tzinfo=UTC)).isoformat()


def merges(repo: Path | str, end: str, since: str) -> list[tuple[str, str]]:
    """The merges on the first-parent line up to end, each with its first parent."""
    listing = run_git(repo, "rev-list", "--first-parent", "--merges", "--parents",
                      f"--since={_start(since)}", commit_of(repo, end))
    return [(line.split()[0], line.split()[1]) for line in listing.splitlines()]


def _changes(repo: Path | str, parent: str, merge: str) -> list[Change]:
    """Everything the merge changed against its first parent."""
    fields = run_git(repo, "diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-abbrev",
                     parent, merge).split("\0")
    changes = []
    for meta, path in zip(fields[::2], fields[1::2], strict=False):
        before, after, status = meta.split()[2:5]
        changes.append(Change(before, after, status, path))
    return changes


def _finished(reader: BlobReader, changes: list[Change]) -> list[str]:
    """The requirements that were there before the merge and became done in it.

    UnreadableRecordError when a record leaves that open.
    """
    before = {PurePosixPath(c.path).stem: c.before for c in changes if c.status != "A"}
    finished = []
    for change in changes:
        name = PurePosixPath(change.path)
        if (change.status == "D" or name.suffix != ".yaml" or name.stem not in before
                or not change.path.startswith(RECORD_DIR)):
            continue
        record = parse_record(reader.read(change.after))
        if record.get("work_status") != "done" or record.get("level") not in _LEVELS:
            continue
        if parse_record(reader.read(before[name.stem])).get("work_status") != "done":
            finished.append(name.stem)
    return finished


def merge_ranks(lists: list[list[str]], limit: int = LIMIT) -> list[str]:
    """Merge the lists of one case rank by rank and keep the first ones."""
    longest = max(map(len, lists), default=0)
    merged = dict.fromkeys(paths[rank] for rank in range(longest)
                           for paths in lists if rank < len(paths))
    return list(merged)[:limit]


def replay(repo: Path | str, end: str, since: str) -> Iterator[Case]:
    """Search the requirements of each case at the state before its merge."""
    cache: BlobCache = {}
    top = top_folder(repo)
    with BlobReader(top) as reader:
        for merge, parent in merges(top, end, since):
            changes = _changes(top, parent, merge)
            try:
                requirements = _finished(reader, changes)
            except UnreadableRecordError as exc:
                yield Case(merge, [], [], [], str(exc))
                continue
            if not 1 <= len(requirements) <= _MOST_REQUIREMENTS:
                continue
            snapshot = load_snapshot(top, parent, reader, cache)
            changed = [c.path for c in changes if c.status != "A"
                       and c.path in snapshot.documents and is_proposable(c.path)]
            if not 1 <= len(changed) <= _MOST_FILES:
                continue
            proposed = merge_ranks([[entry["path"] for entry in propose_at(snapshot, ac_id)]
                                    for ac_id in requirements])
            yield Case(merge, requirements, changed,
                       [path for path in changed if path not in proposed])


def measure(repo: Path | str, end: str, since: str) -> dict[str, float | None]:
    """The cases, the files they changed, how many were proposed, the share, and the merges
    skipped because a record in them cannot be read."""
    replayed = list(replay(repo, end, since))
    cases = [case for case in replayed if not case.unreadable]
    files = sum(len(case.changed) for case in cases)
    found = files - sum(len(case.missed) for case in cases)
    return {"cases": len(cases), "files": files, "found": found,
            "share": round(found / files, 4) if files else None,
            "skipped": len(replayed) - len(cases)}


def main(argv: Sequence[str] | None = None) -> int:
    """Print the measurement as JSON; exit 2 with a message when there is nothing to measure."""
    parser = argparse.ArgumentParser(description="Replay merged pull requests through the search.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--since", required=True)
    args = parser.parse_args(argv)
    try:
        result = measure(args.repo, args.end, args.since)
    except (GitReadError, WrongDateError) as exc:
        sys.stderr.write(f"Nothing was measured: {exc}\n")
        return 2
    sys.stdout.write(json.dumps(result) + "\n")
    if not result["cases"]:
        sys.stderr.write("Nothing was measured: there is no case in this range.\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: New. A requirement the merge itself added is no case, because
#   it cannot be searched before the merge. (#DK-900b-6-i)
# - 2026-12-29 [python-coder]: A merge with an unreadable record is skipped and counted; a
#   wrong date or revision ends with a message instead of a share of 0.0. (#DK-900b-6-i)
# ====================================================================
