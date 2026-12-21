#!/usr/bin/env python3
"""
MODULE: sync_step_audit
GOAL: The additive-only audit of the catch-up step: compare the result with the shared-line tip
    fetched in this call (two-dot, tree against tree), and split every line or binary the result
    lacks into the shared line's content that was lost versus what the branch's own ordinary
    commits deliberately removed.
BUSINESS CONTEXT: BO-4500d-3: the 2026-07-23 and 2026-09-07 incidents lost main's content in a
    textually clean merge. When the step cannot prove a removal was the branch's own, it is
    shared loss (fail closed): a removal made inside a merge commit is never the branch's own,
    and a removed line is only own when an ordinary commit removed that very occurrence (equal text
    alone is no match).
ARCHITECTURE: One `git diff --numstat -z` finds the files; one `git cat-file --batch` reads the
    tip and result versions; one `git log -p` over only the lost paths lists what ordinary
    (non-merge, no rename detection) commits of tip..HEAD removed; `git blame` gives each removed and
    each tip line its origin, and only equal origins are one occurrence. A comparison that fails is
    refused (step_audit_unreadable) and one that reads nothing while the trees differ is
    refused (step_audit_inspected_nothing), never reported as clean.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-3]: Created.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from sync_step_git import Git, Refuse, quote

_CHUNK = 200
_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_BLAME = re.compile(rb"^([0-9a-f]{40}) (\d+) \d+")


class Audit(NamedTuple):
    """The audit's figures and findings."""

    figures: dict
    shared: list
    own: list


def _numstat(git: Git, tip_tree: str, result_tree: str) -> list[tuple[str, str, str]]:
    """Rows (added, deleted, path) of the two-dot tree comparison; refuses when it cannot be read."""
    res = git.run("diff", "--numstat", "-z", "--no-renames", tip_tree, result_tree)
    if res.rc != 0:
        raise Refuse("step_audit_unreadable",
                     f"The comparison of the result with the fetched tip could not be read: {quote(res.err)}")
    rows = []
    for record in filter(None, res.out.split("\0")):
        parts = record.split("\t", 2)
        if len(parts) != 3:
            raise Refuse("step_audit_unreadable", f"The comparison could not be read: unexpected row {record!r}")
        rows.append((parts[0], parts[1], parts[2]))
    return rows


def _batch(git: Git, specs: list[str]) -> dict[str, bytes | None]:
    """Blob contents for 'tree:path' specs through one cat-file --batch (None when absent)."""
    if not specs:
        return {}
    rc, out, err = git.run_bytes("cat-file", "--batch", data=("\n".join(specs) + "\n").encode("utf-8", "surrogateescape"))
    if rc != 0:
        raise Refuse("step_audit_unreadable", f"The comparison could not be read: {quote(err)}")
    found: dict[str, bytes | None] = {}
    pos = 0
    for spec in specs:
        end = out.index(b"\n", pos)
        header = out[pos:end].split(b" ")
        pos = end + 1
        if header[-1] == b"missing":
            found[spec] = None
            continue
        size = int(header[2])
        found[spec] = out[pos:pos + size]
        pos += size + 1
    return found


def _diff_path(line: bytes) -> str:
    """The path of a 'diff --git a/P b/P' header (no renames, so both sides are the same)."""
    rest = line[len(b"diff --git "):]
    length = (len(rest) - 5) // 2
    return rest[2:2 + length].decode("utf-8", "surrogateescape")


def _hunk(lines: list[bytes], at: int) -> tuple[int, int, int]:
    """Read the '@@' line at *at* and skip its body; return (next index, old start, removed-line count)."""
    match = _HUNK.match(lines[at])
    start = int(match.group(1)) if match else 0
    minus = int(match.group(2)) if match and match.group(2) is not None else 1
    removed = minus
    plus = int(match.group(3)) if match and match.group(3) is not None else 1
    at += 1
    while at < len(lines) and (minus > 0 or plus > 0 or lines[at].startswith(b"\\")):
        line = lines[at]
        if line.startswith(b"-") and minus > 0:
            minus -= 1
        elif line.startswith(b"+") and plus > 0:
            plus -= 1
        elif not line.startswith(b"\\"):
            break
        at += 1
    return at, start, removed


def _removed_by_ordinary_commits(git: Git, tip: str, paths: list[str]) -> tuple[dict[str, list], dict[str, list]]:
    """(removal hunks (commit, old start, count) per path, binary (old, new) blob pairs per path), merges excluded."""
    removals: dict[str, list] = {}
    binary: dict[str, list] = {}
    for start in range(0, len(paths), _CHUNK):
        rc, out, err = git.run_bytes("--literal-pathspecs", "log", f"{tip}..HEAD", "--no-merges", "--no-renames",
                                     "-p", "-U0", "--full-index", "--format=%x01%H", "--", *paths[start:start + _CHUNK])
        if rc != 0:
            raise Refuse("step_audit_unreadable", f"The comparison could not be read: {quote(err)}")
        _parse_log(out.split(b"\n"), removals, binary)
    return removals, binary


def _parse_log(lines: list[bytes], removals: dict[str, list], binary: dict[str, list]) -> None:
    """Fold one `git log -p` output into the per-path removal hunks and binary blob pairs."""
    path, commit, at = None, "", 0
    while at < len(lines):
        line = lines[at]
        if line.startswith(b"\x01"):
            commit = line[1:].decode()
        elif line.startswith(b"diff --git "):
            path = _diff_path(line)
        elif line.startswith(b"index ") and path is not None:
            old, _, rest = line[6:].partition(b"..")
            binary.setdefault(path, []).append((old.decode(), rest.split(b" ")[0].decode()))
        elif line.startswith(b"@@ ") and path is not None:
            at, start, count = _hunk(lines, at)
            at -= 1
            if count:
                removals.setdefault(path, []).append((commit, start, count))
        at += 1


def _blame(git: Git, rev: str, path: str, span: tuple[int, int] | None = None) -> list[tuple[tuple, bytes]]:
    """(occurrence key, text) per line of *path* at *rev*; the key is where git blame says the line came from."""
    window = ["-L", f"{span[0]},{span[1]}"] if span else []
    rc, out, err = git.run_bytes("--literal-pathspecs", "blame", "--line-porcelain", *window, rev, "--", path)
    if rc != 0:
        raise Refuse("step_audit_unreadable", f"The comparison could not be read: {quote(err)}")
    rows, key, name = [], None, b""
    for line in out.split(b"\n"):
        header = _BLAME.match(line)
        if line.startswith(b"\t"):
            rows.append((key, line[1:]))
        elif line.startswith(b"filename "):
            name = line[9:]
            key = (key[0], key[1], name)
        elif header:
            key = (header.group(1), header.group(2), name)
    return rows


def _lost_numbers(git: Git, tip_tree: str, result_tree: str, path: str) -> list[int]:
    """Tip-side line numbers of the lines the result lacks in *path* (exact occurrences, not counts)."""
    rc, out, err = git.run_bytes("--literal-pathspecs", "diff", "-U0", "--no-renames", tip_tree, result_tree,
                                 "--", path)
    if rc != 0:
        raise Refuse("step_audit_unreadable", f"The comparison could not be read: {quote(err)}")
    found: dict[str, list] = {}
    _parse_log(out.split(b"\n"), found, {})
    return [n for _c, start, count in found.get(path, []) for n in range(start, start + count)]


def _own_text(git: Git, tip: tuple[str, str, str], path: str, hunks: list) -> int:
    """How many exact lost tip lines an ordinary commit removed (same blame origin; anything else is shared)."""
    tip_rev, tip_tree, result_tree = tip
    lost = _lost_numbers(git, tip_tree, result_tree, path) if hunks else []
    if not lost:
        return 0
    removed = {key for commit, start, count in hunks
               for key, _text in _blame(git, f"{commit}^", path, (start, start + count - 1))}
    rows = _blame(git, tip_rev, path)
    return sum(1 for number in lost if number <= len(rows) and rows[number - 1][0] in removed)


def _entry(path: str, count: object, whole: bool) -> dict:
    """One {path, deleted_lines, whole_file} entry."""
    return {"path": path, "deleted_lines": count, "whole_file": whole}


def _classify(git: Git, tip: str, tip_tree: str, result_tree: str, rows: list) -> tuple[list, list]:
    """Split the lost lines of every candidate row into (shared, own) entry lists, sorted by path."""
    candidates = [(a, d, p) for a, d, p in rows if d == "-" or int(d) > 0]
    paths = sorted(p for _a, _d, p in candidates)
    if not paths:
        return [], []
    specs = [f"{tree}:{p}" for p in paths for tree in (tip_tree, result_tree)]
    blobs = _batch(git, specs)
    removals, binary = _removed_by_ordinary_commits(git, tip, paths)
    ids = _blob_ids(git, tip_tree, result_tree, [p for a, d, p in candidates if d == "-"])
    shared, own = [], []
    for _a, deleted, path in sorted(candidates, key=lambda row: row[2]):
        old, new = blobs[f"{tip_tree}:{path}"], blobs[f"{result_tree}:{path}"]
        whole = new is None
        if deleted == "-":
            if old is None:
                continue
            is_own = any(o == ids[(tip_tree, path)] and n != o for o, n in binary.get(path, []))
            (own if is_own else shared).append(_entry(path, "binary", whole))
            continue
        count = int(deleted)
        mine = min(count, _own_text(git, (tip, tip_tree, result_tree), path, removals.get(path, [])))
        if mine:
            own.append(_entry(path, mine, whole))
        if count - mine:
            shared.append(_entry(path, count - mine, whole))
    return shared, own


def _blob_ids(git: Git, tip_tree: str, result_tree: str, paths: list[str]) -> dict[tuple[str, str], str]:
    """Object ids of binary paths in the tip tree (needed to match what a commit replaced)."""
    ids: dict[tuple[str, str], str] = {}
    for path in paths:
        res = git.run("rev-parse", "--verify", "-q", f"{tip_tree}:{path}")
        ids[(tip_tree, path)] = res.out.strip()
    return ids


def run(git: Git, tip: str, tip_tree: str, result_tree: str) -> Audit:
    """Audit *result_tree* against the fetched tip; returns figures plus shared-loss and own-deletion entries."""
    rows = _numstat(git, tip_tree, result_tree)
    if not rows and tip_tree != result_tree:
        raise Refuse("step_audit_inspected_nothing",
                     "The comparison inspected nothing: it reported no differing files while the result and the "
                     "fetched tip hold different trees, so the result is not treated as clean.")
    shared, own = _classify(git, tip, tip_tree, result_tree, rows)
    figures = {"compared_against": tip, "files_differing": len(rows), "result_tree": result_tree,
               "shared_tree": tip_tree}
    return Audit(figures, shared, own)
