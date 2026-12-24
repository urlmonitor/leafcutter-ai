"""
MODULE: scripts/ac_store/parent_rollup.py
GOAL: Judge one parent requirement and close it through the existing writer when
    everything beneath it is proven finished (ACD-600c-1).
BUSINESS CONTEXT: A finished piece of work must not leave its parent open. No
    parent is closed without proof; one that stays open is left byte-identical
    and named with the reason.
ARCHITECTURE: Library without a main; scripts/ac_store/close_finished_parents.py
    is its command. "Retired", "live child" and "proven" come from the shared
    modules ac_retirement.py, _done_proof_composite.py and done_proof.py, and
    closing goes through mark_ac_done.mark_ac_done. Order of judgement, first hit
    decides: parent readable and active, has a live child, every live child done,
    every live child proven, a parent built itself has its own proof, the writer
    can accept its child list, the writer. A crash of the writer leaves the
    parent's bytes as they were.

DOC_LINKS:
  - docs/how-to/done-proof-enforcement.md
  - docs/reference/ac-schema.md
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
from pathlib import Path

import yaml

import ac_parent_id
import ac_retirement
import mark_ac_done
from _done_proof_composite import (
    _collect_all_covered_ids,
    _composite_child_ids,
    _unproven_composite_children,
    _verify_composite_eligible,
)
from done_proof import (
    _build_ac_status_map,
    _collect_linked_tests,
    _scan_test_root_for_covers_tags,
    is_covers_tag_waived,
)

# Only these levels are closed from their children alone (ACD-600c-1-iii).
_ROLLUP_LEVELS = ("L0", "L1")


def _read_record(path: Path) -> dict | None:
    """Parse one record file.

    Args:
        path: The record file.

    Returns:
        The parsed mapping, or ``None`` (logged) when it cannot be read.
    """
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        print(f"WARNING: parent_rollup: cannot read {path}: {exc}", file=sys.stderr)
        return None
    return data if isinstance(data, dict) else None


def _names_parent_in_text(path: Path, pattern: re.Pattern[str]) -> bool:
    """Cheap pre-filter: does the file have a top-level ``parent:`` line naming the parent?

    Args:
        path: The record file.
        pattern: Regex matching a ``parent:`` line that names the parent.

    Returns:
        ``True`` on a match; ``False`` otherwise or when the file cannot be read.
    """
    try:
        return pattern.search(path.read_text(encoding="utf-8", errors="replace")) is not None
    except OSError as exc:
        print(f"WARNING: parent_rollup: cannot read {path}: {exc}", file=sys.stderr)
        return False


def _find_children(
    parent_id: str, listed: list[str], paths: dict[str, Path]
) -> tuple[dict[str, dict], list[str]]:
    """Collect the parent's child records: listed, derived from the id, or naming it.

    Args:
        parent_id: The parent being judged.
        listed: AC ids in the parent's ``covered_by``.
        paths: ``{ac_id: record path}`` for the whole store.

    Returns:
        ``(records, unreadable)``: ``{child_id: parsed mapping}`` and the file
        names of children whose record is missing or cannot be read.
    """
    pattern = re.compile(rf"^parent:.*\b{re.escape(parent_id)}(?![\w-])", re.MULTILINE)
    records: dict[str, dict] = {}
    unreadable = [f"{child}.yaml" for child in listed if child not in paths]
    for child_id, path in sorted(paths.items()):
        if child_id == parent_id:
            continue
        by_id = child_id in listed or ac_parent_id.derive_parent_id(child_id) == parent_id
        if not by_id and not _names_parent_in_text(path, pattern):
            continue
        data = _read_record(path)
        if data is None:
            unreadable.append(path.name)
        elif by_id or str(data.get("parent")) == parent_id:
            records[child_id] = data
    return records, unreadable


def _child_entries(ids: list[str], records: dict[str, dict], listed: list[str]) -> list[dict]:
    """Build the ``children`` objects of the answer.

    Args:
        ids: The children that hold the parent open.
        records: ``{child_id: parsed mapping}``.
        listed: AC ids in the parent's ``covered_by``.

    Returns:
        One ``{id, work_status, listed}`` object per id.
    """
    return [
        {"id": i, "work_status": records[i].get("work_status"), "listed": i in listed}
        for i in ids
    ]


def _children_reason(prefix: str, parent_id: str, children: list[dict]) -> str:
    """Word the reason for children that hold the parent open.

    Args:
        prefix: What is wrong with the children.
        parent_id: The parent's AC id.
        children: The ``children`` objects of the answer.

    Returns:
        The reason text, saying which children the parent does not list.
    """
    names = [
        c["id"] if c["listed"] else f"{c['id']} ({parent_id} does not list it)" for c in children
    ]
    return f"{prefix}: {', '.join(names)}"


def _unproven_children(
    parent_id: str, live: list[str], ac_root: Path, test_root: Path, assumed_done: frozenset[str]
) -> list[str]:
    """Name the direct children the shared composite rule does not accept as proven.

    Both halves of the shared rule are asked: the static one the check-done-proof
    hook applies at commit, then the test results. The tests run once for all
    children and only again per child to name the direct one that failed.

    Args:
        parent_id: The parent's AC id.
        live: Its live direct children.
        ac_root: The AC store directory.
        test_root: The test tree.
        assumed_done: Ids counted as done although their record does not say so.

    Returns:
        The direct children without proof; empty when all are proven.
    """
    covered = _collect_all_covered_ids(test_root)
    static = [
        child
        for child in live
        if _unproven_composite_children(
            {"id": parent_id, "covered_by": [child]}, ac_root, covered, assumed_done=assumed_done
        )
    ]
    if static:
        return static
    status_map = _build_ac_status_map(ac_root)
    tags = _scan_test_root_for_covers_tags(test_root)

    def eligible(children: list[str]) -> bool:
        return _verify_composite_eligible(
            parent_id, children, ac_status_map=status_map, all_tags=tags, dangling_tags=[]
        )["eligible"]

    unmapped = [child for child in live if child not in status_map]
    if unmapped or eligible(live):
        return unmapped
    return [child for child in live if not eligible([child])] or live


def _writer_needs_listing(parent_id: str, data: dict, test_root: Path) -> bool:
    """Say whether the writer can judge the parent only through its ``covered_by``.

    The writer accepts a parent by its own linked test or test-free declaration,
    or else by the live children it lists. It never looks for unlisted ones.

    Args:
        parent_id: The parent's AC id.
        data: The parent's parsed record.
        test_root: The test tree.

    Returns:
        ``True`` when the parent has neither a linked test nor a waiver.
    """
    if is_covers_tag_waived(data):
        return False
    return not _collect_linked_tests(parent_id, _scan_test_root_for_covers_tags(test_root))


def _judge_children(
    parent_id: str,
    data: dict,
    paths: dict[str, Path],
    assumed_done: frozenset[str],
    roots: tuple[Path, Path],
) -> dict:
    """Judge an active, open parent: its children first, then its own proof.

    Args:
        parent_id: The parent's AC id.
        data: The parent's parsed record.
        paths: ``{ac_id: record path}`` for the whole store.
        assumed_done: Ids counted as done although their record does not say so.
        roots: ``(ac_root, test_root)``.

    Returns:
        The outcome fields of the entry, would_close or not_closed.
    """
    ac_root, test_root = roots
    listed = _composite_child_ids(data.get("covered_by"))
    records, unreadable = _find_children(parent_id, listed, paths)
    if unreadable:
        return _refusal("record_unreadable", f"cannot read: {', '.join(unreadable)}")
    live = [i for i, r in records.items() if ac_retirement.is_live_child(r, paths)]
    if not live:
        return _refusal("no_live_child", "it has no live child")
    open_ids = [
        i for i in live if records[i].get("work_status") != "done" and i not in assumed_done
    ]
    if open_ids:
        children = _child_entries(open_ids, records, listed)
        return _refusal("open_child", _children_reason("open child", parent_id, children), children)
    unproven = _unproven_children(parent_id, live, ac_root, test_root, assumed_done)
    if unproven:
        children = _child_entries(unproven, records, listed)
        reason = _children_reason("child without proof", parent_id, children)
        return _refusal("child_without_proof", reason, children)
    if (
        data.get("level") not in _ROLLUP_LEVELS
        and not is_covers_tag_waived(data)
        and parent_id not in _collect_all_covered_ids(test_root)
    ):
        return _refusal("no_own_test", "no test of its own")
    if not set(live) & set(listed) and _writer_needs_listing(parent_id, data, test_root):
        children = _child_entries(live, records, listed)
        prefix = "no test of its own and no listed live child to prove it"
        return _refusal(
            "children_not_listed", _children_reason(prefix, parent_id, children), children
        )
    return {"outcome": "would_close", "closes_with": live}


def _refusal(reason_code: str, reason: str, children: list[dict] | None = None) -> dict:
    """Build the fields of a ``not_closed`` entry.

    Args:
        reason_code: Machine-readable cause.
        reason: Human-readable cause.
        children: The children that hold the parent open, if any.

    Returns:
        The outcome fields.
    """
    return {
        "outcome": "not_closed",
        "reason_code": reason_code,
        "reason": reason,
        "children": children or [],
    }


def judge_parent(
    parent_id: str, *, ac_root: Path, test_root: Path, assumed_done: frozenset[str] = frozenset()
) -> dict:
    """Judge one parent without writing anything.

    The keyword arguments are the AC store directory, the test tree scanned for
    covers tags, and the records counted as done although they do not read done yet.

    Args:
        parent_id: The parent's AC id.

    Returns:
        One entry: ``outcome`` (would_close, already_done or not_closed), ``id``,
        ``path``, ``status`` and the fields of that outcome.

    Raises:
        OSError: The store cannot be walked.
    """
    paths = {p.stem: p for p in sorted(ac_root.rglob("*.yaml"))}
    path = paths.get(parent_id)
    entry = {"id": parent_id, "path": "", "status": None}
    if path is None:
        return entry | _refusal("parent_missing", f"no record for {parent_id}")
    entry["path"] = path.relative_to(ac_root).as_posix()
    data = _read_record(path)
    if data is None:
        return entry | _refusal("record_unreadable", f"cannot read: {path.name}")
    entry["status"] = data.get("work_status")
    if data.get("status") != "active":
        return entry | _refusal("not_active", f"status is {data.get('status')!r}, not active")
    if entry["status"] == "done":
        return entry | {"outcome": "already_done"}
    return entry | _judge_children(parent_id, data, paths, assumed_done, (ac_root, test_root))


def _restore(path: Path, before: bytes) -> None:
    """Put *before* back into the record, as atomically as the writer writes it.

    Args:
        path: The record file.
        before: The bytes it held before the writer was asked.

    Raises:
        OSError: The record cannot be read or replaced.
    """
    if path.read_bytes() != before:
        mark_ac_done._atomic_write(path, before.decode("utf-8"))


def _ask_writer(parent_id: str, path: Path, ac_root: Path, test_root: Path) -> str | None:
    """Ask the writer to close *parent_id*; return its reason when the record is not done.

    Closed is decided by reading the record again, never by the exit code. A
    record that does not read done, or whose writer raised, gets back the bytes
    it had before the call; what the writer printed on stderr is passed on.

    Args:
        parent_id: The parent's AC id.
        path: The parent's record file.
        ac_root: The AC store directory.
        test_root: The test tree.

    Returns:
        ``None`` when the record reads done, else the writer's reason.

    Raises:
        OSError: The record cannot be read or restored.
    """
    before = path.read_bytes()
    out, err = io.StringIO(), io.StringIO()
    done = False
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mark_ac_done.mark_ac_done(parent_id, ac_root, test_root=test_root)
        data = _read_record(path)
        done = data is not None and data.get("work_status") == "done"
    finally:
        # No except: the exception travels on to the command, which answers it.
        sys.stderr.write(err.getvalue())
        if not done:
            _restore(path, before)
    if done:
        return None
    printed = err.getvalue().strip() or out.getvalue().strip()
    return printed or f"the writer returned {code} and {parent_id} does not read done"


def close_parent(parent_id: str, *, ac_root: Path, test_root: Path) -> dict:
    """Judge *parent_id* and, when it qualifies, close it through the writer.

    The keyword arguments are the AC store directory and the test tree scanned
    for covers tags.

    Args:
        parent_id: The parent's AC id.

    Returns:
        The entry of :func:`judge_parent`, with ``outcome`` closed when the record
        reads done afterwards, else not_closed with reason_code writer_refused.

    Raises:
        OSError: The store or the record cannot be read or restored.
    """
    entry = judge_parent(parent_id, ac_root=ac_root, test_root=test_root)
    if entry["outcome"] != "would_close":
        return entry
    refused = _ask_writer(parent_id, ac_root / entry["path"], ac_root, test_root)
    if refused is None:
        return entry | {"outcome": "closed"}
    del entry["closes_with"]
    return entry | _refusal("writer_refused", refused)

# DECISION HISTORY
# ================================================================================
# - 2026-12-24 12:00 [python-coder]: Created the parent roll-up (ACD-600c-1); it asks the writer only after its own checks, because the writer sets an unfinished composite to in_progress. (#TICKETLESS reason=acd-600c-1-ac-driven-no-ticket-file)
# - 2026-12-24 14:00 [python-coder]: Review fixes: children_not_listed where the writer would refuse for the child list, and an atomic restore that also runs when the writer raises. (#TICKETLESS reason=acd-600c-1-review-fix)
