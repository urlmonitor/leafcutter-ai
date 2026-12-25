"""
MODULE: scripts/build_orchestration/_wvg_rounds.py
GOAL: The one place that says where a preparation round's reply file lives, and makes it.
BUSINESS CONTEXT: TQ-500g-1-xxii. The test-breaker reply is too long to pass safely inside a
    command. Each round gets its own fresh, empty file, so a reply left by an earlier round is
    never judged against the present code, and the file never shows in the change status.
ARCHITECTURE: ``<workspace>/.leafcutter/wrong-version/<work-key>/<round>/reply.json``, workspace
    being the git top level. ``wrong-version/.gitignore`` holds ``*`` and is written before
    anything else in that folder, whatever the project's own ignore rules say. Rounds are only
    added, never changed or removed. Standard library only; no other file spells the path.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path


def new_reply_file(workspace: Path, work_key: str) -> Path:
    """Create a new round folder for *work_key* holding an empty reply file.

    Args:
        workspace: The git top level of the working tree.
        work_key: The work key, already checked to be one plain path segment.

    Returns:
        The absolute path of the new, empty ``reply.json``.

    Raises:
        OSError: When a folder or file cannot be created.
    """
    base = workspace.resolve() / ".leafcutter" / "wrong-version"
    base.mkdir(parents=True, exist_ok=True)
    (base / ".gitignore").write_bytes(b"*\n")
    round_dir = base / work_key / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
    round_dir.mkdir(parents=True)  # refuses a name already used; kept short for the Windows path limit
    reply = round_dir / "reply.json"
    reply.touch(exist_ok=False)
    return reply


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 14:25 [python-coder]: A fresh reply file per preparation round, self-ignored inside the workspace. (#fast-lane/TQ-500g-1-xxii)
