"""
MODULE: scripts/ac_store/parent_rollup.py
GOAL: Judge one parent requirement and close it through the existing writer when
    everything beneath it is proven finished (ACD-600c-1), and climb from finished
    records one parent at a time towards the goal (ACD-600c-2).
BUSINESS CONTEXT: A finished piece of work must not leave its parent open. No
    parent is closed without proof; one that stays open is left byte-identical
    and named with the reason.
ARCHITECTURE: Library without a main; scripts/ac_store/close_finished_parents.py
    is its command. "Retired", "live child" and "proven" come from the shared
    modules ac_retirement.py, _done_proof_composite.py and done_proof.py, and
    closing goes through mark_ac_done.mark_ac_done. Order of judgement, first hit
    decides: parent readable and active, has a live child, every live child done,
    every live child proven, a parent built itself has a test of its own, the
    writer can accept its child list, the writer's proof of the parent passes
    (asked in both forms), the writer. A crash of the writer leaves the
    parent's bytes as they were. One ProofRun (_proof_run.py) holds what a run
    reads, so the store and the test tree are scanned once per run (ACD-600c-2-i).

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
    _composite_child_ids,
    _unproven_composite_children,
    _verify_composite_eligible,
)
from _proof_run import ProofRun
from done_proof import _collect_linked_tests, is_covers_tag_waived
from test_enforcement import verify_done_eligible

# Only these levels are closed from their children alone (ACD-600c-1-iii).
_ROLLUP_LEVELS = ("L0", "L1")


def _unread(path: Path, run: ProofRun) -> str:
    """Name an unreadable record: its path under the AC root and the error."""
    return f"{path.relative_to(run.ac_root).as_posix()} ({run.error_of(path)})"


def _find_children(
    parent_id: str, listed: list[str], run: ProofRun
) -> tuple[dict[str, dict], list[str]]:
    """Collect the parent's child records: listed, derived from the id, or naming it.

    Args:
        parent_id: The parent being judged.
        listed: AC ids in the parent's ``covered_by``.
        run: What this run has read.

    Returns:
        ``(records, unreadable)``: ``{child_id: parsed mapping}`` and, for each
        child whose record is missing or cannot be read, its name and why.
    """
    pattern = re.compile(rf"^parent:.*\b{re.escape(parent_id)}(?![\w-])", re.MULTILINE)
    records: dict[str, dict] = {}
    unreadable = [f"{child}.yaml (no record)" for child in listed if child not in run.paths]
    for child_id, path in sorted(run.paths.items()):
        if child_id == parent_id:
            continue
        by_id = child_id in listed or ac_parent_id.derive_parent_id(child_id) == parent_id
        if not by_id and not pattern.search(run.text(path)):
            continue
        data = run.data(path)
        if data is None:
            unreadable.append(_unread(path, run))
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
    parent_id: str, live: list[str], run: ProofRun, assumed_done: frozenset[str]
) -> list[str]:
    """Name the direct children the shared composite rule does not accept as proven.

    Both halves of the shared rule are asked: the static one the check-done-proof
    hook applies at commit, then the test results. The run executes each test
    once, so asking again per child to name the direct one that failed is free.

    Args:
        parent_id: The parent's AC id.
        live: Its live direct children.
        run: What this run has read.
        assumed_done: Ids counted as done although their record does not say so.

    Returns:
        The direct children without proof; empty when all are proven.
    """
    covered = run.covered_ids()
    static = [
        child
        for child in live
        if _unproven_composite_children(
            {"id": parent_id, "covered_by": [child]},
            run.ac_root,
            covered,
            store_ids=frozenset(run.paths),
            assumed_done=assumed_done,
            resolve=run.child_data,
        )
    ]
    if static:
        return static
    status_map = run.status_map()
    tags = run.tag_report()[0]

    def eligible(children: list[str]) -> bool:
        return _verify_composite_eligible(
            parent_id,
            children,
            ac_status_map=status_map,
            all_tags=tags,
            dangling_tags=[],
            proof_run=run,
        )["eligible"]

    unmapped = [child for child in live if child not in status_map]
    if unmapped or eligible(live):
        return unmapped
    return [child for child in live if not eligible([child])] or live


def _writer_needs_listing(parent_id: str, data: dict, run: ProofRun) -> bool:
    """Say whether the writer can judge the parent only through its ``covered_by``.

    The writer accepts a parent by its own linked test or test-free declaration,
    or else by the live children it lists. It never looks for unlisted ones.

    Args:
        parent_id: The parent's AC id.
        data: The parent's parsed record.
        run: What this run has read.

    Returns:
        ``True`` when the parent has neither a linked test nor a waiver.
    """
    if is_covers_tag_waived(data):
        return False
    return not _collect_linked_tests(parent_id, run.tag_report()[0])


def _own_refusal(
    parent_id: str, data: dict, run: ProofRun, live: list[str], listed: list[str]
) -> dict | None:
    """Judge what the parent owes itself, after its children were found proven.

    The last question is the writer's own gate, ``verify_done_eligible``, so the
    report-only form promises nothing the closing form refuses. The gate reads
    tests and child references, never a child's ``work_status``, so children
    merely assumed done do not change its answer.

    Args:
        parent_id: The parent's AC id.
        data: The parent's parsed record.
        run: What this run has read.
        live: Its live direct children.
        listed: AC ids in the parent's ``covered_by``.

    Returns:
        The not_closed fields, or ``None`` when nothing of its own holds it open.
    """
    if (
        data.get("level") not in _ROLLUP_LEVELS
        and not is_covers_tag_waived(data)
        and parent_id not in run.covered_ids()
    ):
        return _refusal("no_own_test", "no test of its own")
    if not set(live) & set(listed) and _writer_needs_listing(parent_id, data, run):
        records = {i: run.child_data(i) or {} for i in live}
        children = _child_entries(live, records, listed)
        prefix = "no test of its own and no listed live child to prove it"
        return _refusal(
            "children_not_listed", _children_reason(prefix, parent_id, children), children
        )
    verdict = verify_done_eligible(
        parent_id, ac_root=run.ac_root, test_root=run.test_root, proof_run=run
    )
    if not verdict["eligible"]:
        reason = verdict.get("reason", "coverage gate failed")
        return _refusal("writer_refused", mark_ac_done.refusal_line(parent_id, reason))
    path = run.paths[parent_id]
    try:
        mark_ac_done.updated_record(run.text(path), "done")
    except (ValueError, yaml.YAMLError) as exc:
        print(f"WARNING: parent_rollup: {path.name} cannot be written: {exc}", file=sys.stderr)
        return _refusal("writer_refused", mark_ac_done.unwritable_line(path, exc))
    return None


def _judge_children(
    parent_id: str,
    data: dict,
    run: ProofRun,
    assumed_done: frozenset[str],
) -> dict:
    """Judge an active, open parent: its children first, then its own proof.

    Args:
        parent_id: The parent's AC id.
        data: The parent's parsed record.
        run: What this run has read.
        assumed_done: Ids counted as done although their record does not say so.

    Returns:
        The outcome fields of the entry, would_close or not_closed.
    """
    listed = _composite_child_ids(data.get("covered_by"))
    records, unreadable = _find_children(parent_id, listed, run)
    if unreadable:
        return _refusal("record_unreadable", f"cannot read: {', '.join(unreadable)}")
    live = [i for i, r in records.items() if ac_retirement.is_live_child(r, run.paths)]
    if not live:
        return _refusal("no_live_child", "it has no live child")
    open_ids = [
        i for i in live if records[i].get("work_status") != "done" and i not in assumed_done
    ]
    if open_ids:
        children = _child_entries(open_ids, records, listed)
        return _refusal("open_child", _children_reason("open child", parent_id, children), children)
    unproven = _unproven_children(parent_id, live, run, assumed_done)
    if unproven:
        children = _child_entries(unproven, records, listed)
        reason = _children_reason("child without proof", parent_id, children)
        return _refusal("child_without_proof", reason, children)
    refused = _own_refusal(parent_id, data, run, live, listed)
    if refused is not None:
        return refused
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
    parent_id: str,
    *,
    ac_root: Path,
    test_root: Path,
    assumed_done: frozenset[str] = frozenset(),
    proof_run: ProofRun | None = None,
) -> dict:
    """Judge one parent without writing anything.

    The keyword arguments are the AC store directory, the test tree scanned for
    covers tags, the records counted as done although they do not read done yet,
    and what the run has already read (read here when not given).

    Args:
        parent_id: The parent's AC id.

    Returns:
        One entry: ``outcome`` (would_close, already_done or not_closed), ``id``,
        ``path``, ``status`` and the fields of that outcome.

    Raises:
        OSError: The store cannot be walked.
        ValueError: A root is missing, the store is empty, or *proof_run* was
            built for other roots.
    """
    if proof_run is None:
        proof_run = ProofRun(ac_root=ac_root, test_root=test_root)
    else:
        proof_run.require(ac_root, test_root)
    path = proof_run.paths.get(parent_id)
    entry = {"id": parent_id, "path": "", "status": None}
    if path is None:
        return entry | _refusal("parent_missing", f"no record for {parent_id}")
    entry["path"] = path.relative_to(proof_run.ac_root).as_posix()
    data = proof_run.data(path)
    if data is None:
        return entry | _refusal("record_unreadable", f"cannot read: {_unread(path, proof_run)}")
    entry["status"] = data.get("work_status")
    if data.get("status") != "active":
        return entry | _refusal("not_active", f"status is {data.get('status')!r}, not active")
    if entry["status"] == "done":
        return entry | {"outcome": "already_done"}
    return entry | _judge_children(parent_id, data, proof_run, assumed_done)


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


def _ask_writer(parent_id: str, path: Path, run: ProofRun) -> str | None:
    """Ask the writer to close *parent_id*; return its reason when the record is not done.

    Closed is decided by reading the record again, never by the exit code. A
    record that does not read done, or whose writer raised, gets back the bytes
    it had before the call; what the writer printed on stderr is passed on.

    Args:
        parent_id: The parent's AC id.
        path: The parent's record file.
        run: What this run has read, built for the writer's two roots.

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
            code = mark_ac_done.mark_ac_done(
                parent_id, run.ac_root, test_root=run.test_root, proof_run=run
            )
        data = run.reread(path)
        done = data is not None and data.get("work_status") == "done"
    finally:
        # No except: the exception travels on to the command, which answers it.
        sys.stderr.write(err.getvalue())
        if not done:
            _restore(path, before)
            run.reread(path)
    if done:
        return None
    printed = err.getvalue().strip() or out.getvalue().strip()
    return printed or f"the writer returned {code} and {parent_id} does not read done"


def close_parent(
    parent_id: str, *, ac_root: Path, test_root: Path, proof_run: ProofRun | None = None
) -> dict:
    """Judge *parent_id* and, when it qualifies, close it through the writer.

    The keyword arguments are the AC store directory, the test tree scanned for
    covers tags, and what the run has already read (read here when not given).

    Args:
        parent_id: The parent's AC id.

    Returns:
        The entry of :func:`judge_parent`, with ``outcome`` closed when the record
        reads done afterwards, else not_closed with reason_code writer_refused.

    Raises:
        OSError: The store or the record cannot be read or restored.
        ValueError: A root is missing, the store is empty, or *proof_run* was
            built for other roots.
    """
    if proof_run is None:
        proof_run = ProofRun(ac_root=ac_root, test_root=test_root)
    else:
        proof_run.require(ac_root, test_root)
        proof_run.refresh_family(parent_id)
    entry = judge_parent(parent_id, ac_root=ac_root, test_root=test_root, proof_run=proof_run)
    if entry["outcome"] != "would_close":
        return entry
    refused = _ask_writer(parent_id, proof_run.paths[parent_id], proof_run)
    if refused is None:
        return entry | {"outcome": "closed"}
    del entry["closes_with"]
    return entry | _refusal("writer_refused", refused)


def _parents_of(run: ProofRun) -> dict[str, list[str]]:
    """Map every record to its parents: listing it, its id's parent, or named by it.

    Args:
        run: What this run has read.

    Returns:
        ``{child_id: sorted parent ids}``; a derived parent may have no record.
    """
    parents: dict[str, set[str]] = {}
    for ac_id, path in run.paths.items():
        data = run.links(path)
        for child in _composite_child_ids(data.get("covered_by")):
            parents.setdefault(child, set()).add(ac_id)
        for parent in (ac_parent_id.derive_parent_id(ac_id), run.parent_field(ac_id)):
            if parent:
                parents.setdefault(ac_id, set()).add(parent)
    return {child: sorted(found - {child}) for child, found in parents.items()}


def _climb_order(
    finished: list[str], parents: dict[str, list[str]], run: ProofRun
) -> tuple[list[str], dict[str, list[str]], list[str]]:
    """Order everything above the finished records so each follows what is beneath it.

    Args:
        finished: The records the climb starts from.
        parents: ``{child_id: parent ids}``.
        run: What this run has read.

    Returns:
        ``(order, edges, loops)``: every record reached, beneath before above and
        deepest level first; the parent links without those closing a loop; and
        the parents at which a loop was cut.
    """
    edges: dict[str, list[str]] = {}
    loops: list[str] = []
    active: set[str] = set()

    def walk(node: str) -> None:
        if node in edges:
            return
        edges[node] = []
        active.add(node)
        for parent in parents.get(node, []):
            if parent in active:
                loops.append(parent)
                continue
            edges[node].append(parent)
            walk(parent)
        active.discard(node)

    for start in finished:
        walk(start)

    def rank(node: str) -> tuple[int, str]:
        level = str((run.child_data(node) or {}).get("level") or "")
        return (-int(level[1:]) if level[1:].isdigit() else 0, node)

    waiting = dict.fromkeys(edges, 0)
    for above in edges.values():
        for parent in above:
            waiting[parent] += 1
    order: list[str] = []
    ready = [node for node, count in waiting.items() if not count]
    while ready:
        node = min(ready, key=rank)
        ready.remove(node)
        order.append(node)
        for parent in edges[node]:
            waiting[parent] -= 1
            if not waiting[parent]:
                ready.append(parent)
    return order, edges, list(dict.fromkeys(loops))


def open_parents(run: ProofRun) -> list[str]:
    """List the open parents of the store, deepest level first (ACD-600c-5).

    A child is one by the rule of ACD-600c-1-i: listed, derived from the id, or
    naming its parent. A parent whose record cannot be read is listed too, since
    nothing shows it is finished.

    Args:
        run: What this run has read.

    Returns:
        The ids of active records that do not read done and have a child, each
        after the parents beneath it.
    """
    parents = _parents_of(run)
    with_child = {parent for found in parents.values() for parent in found}

    def is_open(ac_id: str) -> bool:
        data = run.child_data(ac_id)
        return data is None or (data.get("status") == "active" and data.get("work_status") != "done")

    order = _climb_order(sorted(run.paths), parents, run)[0]
    return [i for i in order if i in with_child and i in run.paths and is_open(i)]


def _consider(
    parent_id: str,
    run: ProofRun,
    finished: set[str],
    report_only: bool,
    only: frozenset[str] | None,
) -> dict:
    """Judge one parent of the climb and, unless limited, close it.

    Args:
        parent_id: The parent's AC id.
        run: What this run has read.
        finished: The records that are finished records of this run.
        report_only: Write nothing and count *finished* as done.
        only: The parents that may be closed; ``None`` for no limit.

    Returns:
        The parent's entry, its ``closes_with`` narrowed to *finished*.
    """
    roots = {"ac_root": run.ac_root, "test_root": run.test_root, "proof_run": run}
    allowed = only is None or parent_id in only
    if report_only or not allowed:
        assumed = frozenset(finished) if report_only else frozenset()
        entry = judge_parent(parent_id, assumed_done=assumed, **roots)
    else:
        entry = close_parent(parent_id, **roots)
    if not allowed and entry["outcome"] == "would_close":
        del entry["closes_with"]
        return entry | _refusal("not_requested", "not in the list of parents to close")
    if "closes_with" in entry:
        entry["closes_with"] = [i for i in entry["closes_with"] if i in finished]
    return entry


def _climb(
    answer: dict,
    finished_ids: list[str],
    run: ProofRun,
    report_only: bool,
    only: frozenset[str] | None,
) -> None:
    """Consider every parent above *finished_ids* and file each entry in *answer*.

    Args:
        answer: The answer object, filled as the climb goes.
        finished_ids: The records the climb starts from.
        run: What this run has read.
        report_only: Write nothing.
        only: The parents that may be closed; ``None`` for no limit.
    """
    order, edges, loops = _climb_order(list(finished_ids), _parents_of(run), run)
    finished = set(finished_ids)
    reached: set[str] = set()
    for node in order:
        if node in reached:
            entry = _consider(node, run, finished, report_only, only)
            outcome = entry.pop("outcome")
            answer[outcome].append(node if outcome == "already_done" else entry)
            if outcome == "not_closed":
                continue
            if outcome != "already_done":
                finished.add(node)
        elif node not in finished_ids:
            continue
        reached.update(edges[node])
    named = {e["id"] for key in ("closed", "would_close", "not_closed") for e in answer[key]}
    for node in loops:
        if node not in named:
            path = run.paths.get(node)
            entry = {"id": node, "path": "", "status": None}
            if path is not None:
                entry["path"] = path.relative_to(run.ac_root).as_posix()
                entry["status"] = (run.data(path) or {}).get("work_status")
            answer["not_closed"].append(
                entry | _refusal("parent_loop", f"the parent chain of {node} forms a loop")
            )


def roll_up(
    finished_ids: list[str],
    *,
    ac_root: Path,
    test_root: Path,
    report_only: bool = False,
    only: frozenset[str] | None = None,
    proof_run: ProofRun | None = None,
) -> dict:
    """Climb from the finished records, one parent at a time, towards the goal.

    A parent is considered once, after everything beneath it in the climb. The
    climb goes on above a parent only when it closed, would close or already
    reads done.

    Args:
        finished_ids: The records the climb starts from.
        ac_root: The AC store directory.
        test_root: The test tree scanned for covers tags.
        report_only: Write nothing; fill ``would_close`` instead of ``closed``.
        only: The parents that may be closed; ``None`` for no limit.
        proof_run: What the caller has already read; read here when not given.

    Returns:
        ``{closed, would_close, already_done, not_closed, error}``.

    Raises:
        OSError: The store or a record cannot be read or restored.
        ValueError: A root is missing, the store is empty, or *proof_run* was
            built for other roots. An exception raised during the climb carries
            what was gathered so far as ``partial_answer``.
    """
    if proof_run is None:
        proof_run = ProofRun(ac_root=ac_root, test_root=test_root)
    else:
        proof_run.require(ac_root, test_root)
    answer: dict = {
        "closed": [], "would_close": [], "already_done": [], "not_closed": [], "error": None
    }
    try:
        _climb(answer, finished_ids, proof_run, report_only, only)
    except Exception as exc:
        # Parents closed before the failure stay closed, so the caller must learn of them.
        vars(exc)["partial_answer"] = answer
        raise
    return answer


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 12:00 [python-coder]: Created the parent roll-up (ACD-600c-1); it asks the writer only after its own checks, because the writer sets an unfinished composite to in_progress. (#TICKETLESS reason=acd-600c-1-ac-driven-no-ticket-file)
# - 2026-12-24 14:00 [python-coder]: Review fixes: children_not_listed where the writer would refuse for the child list, and an atomic restore that also runs when the writer raises. (#TICKETLESS reason=acd-600c-1-review-fix)
# - 2026-12-24 16:00 [python-coder]: Added roll_up, a climb ordered beneath-before-above, and moved all reading into ProofRun (ACD-600c-2, -2-i). (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
# - 2026-12-24 18:00 [python-coder]: Review fix: judge_parent asks the writer's proof of the parent itself, so report-only and closing agree. (#TICKETLESS reason=acd-600c-2-review-fix)
# - 2026-12-24 20:00 [python-coder]: Judges writability, keeps the partial answer on an exception, and roll_up takes proof_run. (#TICKETLESS reason=acd-600c-2-second-review-fix)
# - 2026-12-24 23:00 [python-coder]: Added open_parents for find_closable_parents.py; record_unreadable names path and error (ACD-600c-5, -5-i). (#TICKETLESS reason=acd-600c-5-ac-driven-no-ticket-file)
