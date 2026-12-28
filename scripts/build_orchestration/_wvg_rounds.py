"""
MODULE: scripts/build_orchestration/_wvg_rounds.py
GOAL: The one place that says where a preparation round's reply file lives, and makes it, and where the
    finish step keeps the reply as received and the prepared wrong versions for review.
BUSINESS CONTEXT: TQ-500g-1-xxii. The test-breaker reply is too long to pass safely inside a
    command. Each round gets its own fresh, empty file, so a reply left by an earlier round is
    never judged against the present code, and the file never shows in the change status.
ARCHITECTURE: ``<workspace>/.leafcutter/wrong-version/<work-key>/<round>/reply.json``, workspace
    being the git top level. ``wrong-version/.gitignore`` holds ``*`` and is written before
    anything else in that folder, whatever the project's own ignore rules say. Rounds are only
    added, never changed or removed. TQ-500g-1-xxviii: the finish step keeps each of its runs under
    ``<git-dir>/leafcutter/kept/<work-key>/<round>/`` (``reply.json`` and ``versions/``), a place that
    never moves and never shows in the change status. Standard library only; no other file spells the path.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import gate_verdict_records as gvr

_LOG = logging.getLogger("wrong_version_gate")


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


def keep_reply(test_root: Path, work_key: str, reply: bytes) -> Path:
    """Keep *reply* byte for byte in a new kept round of *work_key*.

    Args:
        test_root: The working-tree root.
        work_key: The work key.
        reply: The reply as it was received.

    Returns:
        The absolute path of the kept ``reply.json``.

    Raises:
        ValueError: When there is no place to keep it (no git directory, or a work key that is not
            one plain path segment).
        OSError: When the folder or file cannot be written.
    """
    if not work_key.strip() or work_key in {".", ".."} or re.search(r"[\\/:\x00]", work_key):
        msg = f"the work key {work_key!r} is not one plain path segment"
        raise ValueError(msg)
    try:
        base = gvr.verdicts_root(test_root).parent  # <git-dir>/leafcutter
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.warning("no git directory for %s: %s", test_root, exc)
        msg = f"no git directory: {exc}"
        raise ValueError(msg) from exc
    round_dir = base / "kept" / work_key / uuid.uuid4().hex[:8]
    round_dir.mkdir(parents=True)  # refuses a name already used
    kept = round_dir / "reply.json"
    kept.write_bytes(reply)
    return kept


def _prepared(manifest: dict) -> list[dict]:
    """The manifest's entries of the prepared wrong versions."""
    return [e for e in manifest["entries"] if e["status"] == "prepared"]


def prepared_versions(manifest_path: str) -> list[dict]:
    """``[{name, files, source}]`` of the prepared wrong versions, without their text.

    Args:
        manifest_path: The manifest the writer has just written.

    Returns:
        One row per prepared wrong version.

    Raises:
        OSError: When the manifest cannot be read.
        ValueError: When the manifest is not JSON.
        KeyError: When the manifest lacks a field.
    """
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    return [{"name": e["name"], "files": [f["path"] for f in e["files"]], "source": e["source"]}
            for e in _prepared(manifest)]


def keep_versions(round_dir: Path, manifest_path: str) -> Path:
    """Copy the writer's manifest and altered copies into ``<round_dir>/versions``.

    The writer moves its own files away at the next round; this copy stays, and its manifest
    names the kept copies.

    Args:
        round_dir: The kept round of this finish step.
        manifest_path: The manifest the writer has just written.

    Returns:
        The kept folder.

    Raises:
        OSError: When a file cannot be read or written; a half-made folder is removed first.
        ValueError: When the manifest is not JSON.
        KeyError: When the manifest lacks a field.
    """
    source = Path(manifest_path)
    target = round_dir / "versions"
    target.mkdir()
    try:
        _copy_versions(source, target)
    except (OSError, ValueError, KeyError) as exc:
        shutil.rmtree(target, ignore_errors=True)
        _LOG.warning("the copy into %s failed: %s", target, exc)
        if target.exists():
            msg = f"{exc}; an unfinished copy is left at {target}"
            raise OSError(msg) from exc
        raise
    return target


def _copy_versions(source: Path, target: Path) -> None:
    """Copy the altered copies, then write the manifest that names them there."""
    if (source.parent / "copies").is_dir():
        shutil.copytree(source.parent / "copies", target / "copies")
    manifest = json.loads(source.read_text(encoding="utf-8"))
    for item in [f for e in _prepared(manifest) for f in e["files"]]:
        item["altered_copy"] = str(target / Path(item["altered_copy"]).relative_to(source.parent))
    (target / source.name).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 14:25 [python-coder]: A fresh reply file per preparation round, self-ignored inside the workspace. (#fast-lane/TQ-500g-1-xxii)
# - 2026-12-26 [python-coder]: The finish step keeps the reply and the prepared versions of each run under the git directory. (#fast-lane/TQ-500g-1-xxviii)
# - 2026-12-26 [python-coder]: A failed copy removes its folder; no import of the pin store, so the gate's import stays light. (#fast-lane/TQ-500g-1-xxviii)
