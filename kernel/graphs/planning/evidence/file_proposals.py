"""
MODULE: kernel.graphs.planning.evidence.file_proposals
GOAL: Tell the technical planner which files each handed requirement will probably change.
BUSINESS CONTEXT: DK-900d-1-vii. The planner works from what it is sent, and it was sent no path:
    three planning runs got a requirement without files, one of them failed because of it.
ARCHITECTURE: The search is that of kernel.graphs.build_run.file_choice (DK-900b-6-i), asked at the
    workspace's HEAD, where the earlier stages are saved. A file is shown as one line: path, why it
    was found and a short excerpt. All records share MOST_BYTES. A search that fails is said in the
    text: the planner then names no files and a person is asked (DK-900d-1-viii).
"""

# criterion: DK-900d-1-vii
from __future__ import annotations

from collections.abc import Sequence
import logging
from pathlib import Path
import re

from kernel.graphs.build_run.file_choice.git_read import BlobReader, GitReadError
from kernel.graphs.build_run.file_choice.search import RequirementNotFoundError, propose_at
from kernel.graphs.build_run.file_choice.snapshot import Snapshot, load_snapshot

logger = logging.getLogger(__name__)

#: What the proposals of all records together may add to the planner's call: 8,000 tokens in the
#: count of the step's allowance.
MOST_BYTES = 16_000
_INTRO = ("Files a search found for each record, best first: path | why it was found | what it "
          "holds. A file described for an earlier record is not described again.")
_LEFT_OUT = "({} more were found and are left out for their size)"
_EXCERPT = 110
_REASON = 300
#: What a file says about itself: the GOAL line of a module, the title of a page, else the first
#: line of its docstring.
_ABOUT = tuple(re.compile(pattern, re.MULTILINE) for pattern in (
    r"^(?:\W*)GOAL:[ \t]*(\S.*)", r"^title:[ \t]*(\S.*)", r"^#[ \t]+(\S.*)", r'^"""[ \t]*(\S.*)'))


def _size(lines: Sequence[str]) -> int:
    """The bytes of the lines, each with its line end."""
    return sum(len(line.encode("utf-8")) + 1 for line in lines)


def _excerpt(snapshot: Snapshot, path: str) -> str:
    """What the file says about itself in one short line; '' when it does not."""
    head = snapshot.reader.read(snapshot.blobs[path])[:4000].decode("utf-8", "replace")
    for pattern in _ABOUT:
        found = pattern.search(head)
        if found:
            return " ".join(found.group(1).split())[:_EXCERPT]
    return ""


def _of_record(snapshot: Snapshot, ac_id: str, room: int, shown: set[str]) -> list[str]:
    """The lines of one record: its files as far as the room goes, and how many are left out."""
    lines = [f"### {ac_id}"]
    try:
        found = propose_at(snapshot, ac_id)
    except RequirementNotFoundError as exc:
        logger.warning("no files are proposed for %s: %s", ac_id, exc)
        return [*lines, f"nothing was searched: {str(exc)[:_REASON]}"]
    if not found:
        return [*lines, "the search found no file"]
    room -= _size([_LEFT_OUT.format(len(found))])
    for number, entry in enumerate(found):
        path = entry["path"]
        about = "" if path in shown else _excerpt(snapshot, path)
        line = " | ".join(part for part in (f"- {path}", entry["reason"], about) if part)
        if _size([*lines, line]) > room:
            return [*lines, _LEFT_OUT.format(len(found) - number)]
        lines.append(line)
        shown.add(path)
    return lines


def proposals(workspace: Path, ac_ids: Sequence[str]) -> str:
    """Return the files the search proposes for each requirement, as text of at most MOST_BYTES.

    Args:
        workspace: The authoring workspace; its HEAD is searched.
        ac_ids: The handed requirements.

    Returns:
        str: One part per requirement; the reason when nothing could be searched.
    """
    lines = [_INTRO]
    shown: set[str] = set()
    try:
        with BlobReader(workspace) as reader:
            snapshot = load_snapshot(workspace, "HEAD", reader)
            for number, ac_id in enumerate(ac_ids):
                room = (MOST_BYTES - _size(lines)) // (len(ac_ids) - number)
                lines += _of_record(snapshot, ac_id, room, shown)
    except GitReadError as exc:
        logger.warning("no files are proposed in %s: %s", workspace, exc)
        return f"The files of the project could not be searched: {str(exc)[:_REASON]}"
    return "\n".join(lines)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New module. (#DK-900d-1-vii)
# ====================================================================
