"""
MODULE: check_ac_dangling_refs.py
GOAL: Refuse a change that leaves a depends_on or expects_from reference in the AC store
    without the record it names (ACS-100a-6).
BUSINESS CONTEXT: PR #1611 reached main with four references to records that did not exist.
    A reference is missing when no record in the store has that id once the change is applied.
ARCHITECTURE: Judges the whole store as it is STAGED (git index blobs, never the working
    tree). A record whose content is in no parent is loaded whole with the YAML loader; of any
    other it reads only id, depends_on and expects_from: their plain shapes by
    _ac_reference_fields, everything else by the YAML loader. When no parent holds any record
    (the whole-store job's empty base commit), every record takes that fast path, because
    loading them all whole takes minutes. A missing reference is refused when
    the change added or edited the record holding it (a path of the shared _authored_change
    derivation, ADR-038, whose content is in no parent), or when no parent of the commit had
    that reference missing. Parents are HEAD and every MERGE_HEAD line. A store identical to
    a parent's passes without reading a record. Anything staged that cannot be read, and any
    git failure, is reported as could_not_check and exits non-zero. A parent's record need
    not be readable, so that it can be repaired: its references excuse nothing, and its id
    (its ``id:`` line, else the staged id at its path, else its file name) counts as having
    existed, so a gap naming it is new (an unreadable parent record whose real ID its text
    hides can let a gap pass). Registered with always_run: pre-commit leaves deleted
    files out of its file list. Known gap: after a cherry-pick conflict, an edited record that
    keeps an old gap passes locally.
DOC_LINKS:
  - docs/explanation/traceability-guardrails.md
  - docs/acceptance-criteria/ac-store/ACS-100-structured-requirements/ACS-100a-6.yaml

DECISION HISTORY
# - 2026-12-26 [python-coder]: Created. (#ACS-100a-6)
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True  # a hook must leave the working copy as it found it

import yaml
from _ac_reference_fields import read_plain_fields
from _authored_change import get_authored_change
from _file_size_ratchet import PreviousLengthSourceError, merge_parent_revisions
from _operation_record import read_git
from check_outcome import OUTCOME_COULD_NOT_CHECK, OUTCOME_OK, OUTCOME_REFUSED, emit_result

_PREFIX = "[check-ac-dangling-refs]"
_STORE = "docs/acceptance-criteria"
_REGISTRY = f"{_STORE}/index.yaml"  # the component registry: it has no id and is not a record
_GIT_TIMEOUT = 120
_TOP_LEVEL_KEY = re.compile(r"^[^\s#\-\[\]{}?&*!|>%@`][^\n]*?:(?=\s|$)", re.MULTILINE)
_WANTED_KEY = re.compile(r"""["']?(id|depends_on|expects_from)["']?[^\S\n]*:(?=\s|$)""")
_MERGE_KEY = re.compile(r"""^["']?<<["']?\s*:""", re.MULTILINE)  # may inherit any field
_ID_LINE = re.compile(r"""^["']?id["']?\s*:[ \t]*["']?([^\s"'#\[{|>&*]+)""", re.MULTILINE)


class CouldNotCheck(Exception):
    """The store could not be judged; the message names the cause."""


class Record(NamedTuple):
    """The id of one AC record and its ``(field, target id)`` references."""

    ac_id: str
    refs: tuple[tuple[str, str], ...]


class Unreadable(NamedTuple):
    """A record blob whose id or reference fields cannot be read."""

    cause: str
    id_line: str | None


class Finding(NamedTuple):
    """One reference that names a record the store does not hold."""

    path: str
    ac_id: str
    field: str
    target: str


def _git(root: Path | None, *args: str) -> str:
    """Return the output of ``git <args>`` or raise CouldNotCheck."""
    output, problem = read_git(list(args), root)
    if output is None:
        raise CouldNotCheck(problem)
    return output


def _is_record(path: str) -> bool:
    """Say whether *path* is an AC record of the store."""
    return path.startswith(f"{_STORE}/") and path.endswith(".yaml") and path != _REGISTRY


def _index_listing(root: Path) -> dict[str, str]:
    """Return ``{path: blob sha}`` of every record in the git index."""
    listing: dict[str, str] = {}
    for entry in _git(root, "ls-files", "-s", "-z", "--", f"{_STORE}/").split("\0"):
        meta, _, path = entry.partition("\t")
        if not _is_record(path):
            continue
        _mode, sha, stage = meta.split()
        if stage != "0":
            msg = f"the index holds an unresolved merge conflict in {path}"
            raise CouldNotCheck(msg)
        listing[path] = sha
    return listing


def _tree_listing(root: Path, revision: str) -> dict[str, str]:
    """Return ``{path: blob sha}`` of every record in the commit *revision*."""
    listing: dict[str, str] = {}
    output = _git(root, "ls-tree", "-r", "-z", "--full-tree", revision, "--", f"{_STORE}/")
    for entry in output.split("\0"):
        meta, _, path = entry.partition("\t")
        if _is_record(path):
            listing[path] = meta.split()[2]
    return listing


def _parent_listings(root: Path) -> list[dict[str, str]]:
    """Return the record listing of every parent of the commit in progress."""
    head, _problem = read_git(["rev-parse", "-q", "--verify", "HEAD"], root)
    if head is None:  # no commit yet; the index was already read, so git itself works
        return []
    return [_tree_listing(root, rev) for rev in ["HEAD", *merge_parent_revisions()]]


def _read_blobs(root: Path, shas: list[str]) -> dict[str, bytes]:
    """Return ``{sha: content}`` for *shas* through one ``git cat-file --batch``."""
    if not shas:
        return {}
    try:
        done = subprocess.run(
            ["git", "cat-file", "--batch"], cwd=root, input="".join(f"{s}\n" for s in shas).encode(),
            capture_output=True, timeout=_GIT_TIMEOUT, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        msg = f"`git cat-file --batch` could not run: {exc}"
        raise CouldNotCheck(msg) from exc
    if done.returncode != 0:
        msg = f"`git cat-file --batch` failed with exit status {done.returncode}"
        raise CouldNotCheck(msg)
    blobs: dict[str, bytes] = {}
    data, start = done.stdout, 0
    for sha in shas:
        end = data.find(b"\n", start)
        header = data[start:end].split()
        if end < 0 or len(header) != 3:
            msg = f"git could not read the object {sha}"
            raise CouldNotCheck(msg)
        size = int(header[2])
        blobs[sha] = data[end + 1 : end + 1 + size]
        start = end + size + 2
    return blobs


def _wanted_lines(text: str) -> str:
    """Return only the id, depends_on and expects_from blocks of a record's text."""
    starts = [found.start() for found in _TOP_LEVEL_KEY.finditer(text)]
    return "".join(
        text[start:end]
        for start, end in zip(starts, [*starts[1:], len(text)])
        if _WANTED_KEY.match(text, start)
    )


def _load_fields(text: str) -> object:
    """Parse the three fields; fall back to the whole record when that is not enough.

    A top-level merge key can bring in any field, so such a record is loaded whole.

    Raises:
        yaml.YAMLError: the whole record is not readable YAML.
    """
    if _MERGE_KEY.search(text):
        return yaml.safe_load(text)
    snippet = _wanted_lines(text)
    if (plain := read_plain_fields(snippet)) is not None:
        return plain
    try:
        data = yaml.safe_load(snippet)
    except yaml.YAMLError:
        data = None  # e.g. an alias defined under another key: judge the whole record
    if isinstance(data, dict) and "id" in data:
        return data
    return yaml.safe_load(text)


def _depends_on_refs(value: object) -> list[tuple[str, str]]:
    """Return the references of a depends_on value.

    Raises:
        ValueError: the value is not a list of record ids.
    """
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        msg = "depends_on is not a list of record ids"
        raise ValueError(msg)
    return [("depends_on", item) for item in value]


def _expects_from_refs(value: object) -> list[tuple[str, str]]:
    """Return the references of an expects_from value (one mapping or a list of them).

    Free text and a mapping without ac_id name no record and are not references.

    Raises:
        ValueError: the value, or an ac_id in it, has a shape that cannot be read.
    """
    refs: list[tuple[str, str]] = []
    for item in value if isinstance(value, list) else [value]:
        if item is None or isinstance(item, str):
            continue
        if not isinstance(item, dict):
            msg = "expects_from holds something that is neither a mapping nor text"
            raise ValueError(msg)
        target = item.get("ac_id")
        if target is None:
            continue
        if not isinstance(target, str):
            msg = "expects_from.ac_id is not a record id"
            raise ValueError(msg)
        refs.append(("expects_from", target))
    return refs


def _parse_record(content: bytes, whole: bool) -> Record | Unreadable:
    """Return the Record of one blob, or why it cannot be read.

    Args:
        content: the blob.
        whole: load the whole record, so that broken YAML anywhere in it makes it unreadable.
    """
    try:
        load = yaml.safe_load if whole else _load_fields
        data = load(content.decode("utf-8-sig").replace("\r\n", "\n"))
        if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"]:
            msg = "it has no readable id"
            raise ValueError(msg)
        refs = _depends_on_refs(data.get("depends_on")) + _expects_from_refs(data.get("expects_from"))
    except (ValueError, yaml.YAMLError) as exc:
        id_line = _ID_LINE.search(content.decode("utf-8", errors="replace"))
        return Unreadable(" ".join(str(exc).split()), id_line.group(1) if id_line else None)
    return Record(data["id"], tuple(dict.fromkeys(refs)))


def _read_records(
    root: Path,
    listing: dict[str, str],
    cache: dict[str, Record | Unreadable],
    whole: frozenset[str] = frozenset(),
) -> tuple[dict[str, Record], dict[str, Unreadable]]:
    """Return the readable and the unreadable records of *listing*, parsing each blob once.

    The blobs named in *whole* are loaded completely.
    """
    for sha, content in _read_blobs(root, list({s for s in listing.values() if s not in cache})).items():
        cache[sha] = _parse_record(content, sha in whole)
    records = {path: cache[sha] for path, sha in listing.items()}
    return (
        {path: r for path, r in records.items() if isinstance(r, Record)},
        {path: r for path, r in records.items() if isinstance(r, Unreadable)},
    )


def _missing(records: dict[str, Record], hidden_ids: frozenset[str] = frozenset()) -> list[Finding]:
    """Return every reference in *records* to an id that no record holds or may have held."""
    ids = hidden_ids.union(record.ac_id for record in records.values())
    return [
        Finding(path, record.ac_id, field, target)
        for path, record in sorted(records.items())
        for field, target in record.refs
        if target not in ids
    ]


def _missing_before(
    root: Path,
    listing: dict[str, str],
    cache: dict[str, Record | Unreadable],
    staged: dict[str, Record],
) -> list[Finding]:
    """Return the references one parent already had missing.

    An unreadable parent record may have held its ``id:`` line's id, else the id now staged
    at its path, else its file name. A gap naming that id is not known to be old.
    """
    records, broken = _read_records(root, listing, cache)
    hidden = frozenset(
        bad.id_line or (staged[path].ac_id if path in staged else Path(path).stem)
        for path, bad in broken.items()
    )
    return _missing(records, hidden)


def _edited_paths(root: Path, index: dict[str, str], parents: list[dict[str, str]]) -> set[str]:
    """Return the records this change added or edited: content no parent holds."""
    authored = get_authored_change(root)
    if authored.could_not_check:
        raise CouldNotCheck(str(authored.error))
    parent_blobs = {sha for listing in parents for sha in listing.values()}
    return {path for path in authored.paths if path in index and index[path] not in parent_blobs}


def _refused(root: Path) -> list[Finding]:
    """Return the missing references this change may not commit."""
    index = _index_listing(root)
    parents = _parent_listings(root)
    if index in parents:  # nothing in the store is new: nothing broke, nothing was edited
        return []
    cache: dict[str, Record | Unreadable] = {}
    parent_blobs = {sha for listing in parents for sha in listing.values()}
    new_blobs = frozenset(index.values()) - parent_blobs if parent_blobs else frozenset()
    staged, broken = _read_records(root, index, cache, new_blobs)
    if broken:
        path, bad = min(broken.items())
        msg = f"{path} cannot be read: {bad.cause}"
        raise CouldNotCheck(msg)
    missing = _missing(staged)
    if not missing:
        return []
    before = {
        finding[1:]
        for listing in parents
        for finding in _missing_before(root, listing, cache, staged)
    }
    edited = _edited_paths(root, index, parents)
    return [f for f in missing if f.path in edited or f[1:] not in before]


def _report(findings: list[Finding]) -> None:
    """Print the refusal. The header comes first: pre-commit strips leading whitespace."""
    print(f"{_PREFIX} REFUSED: {len(findings)} reference(s) name a record that is not in the AC store:")
    for finding in findings:
        print(
            f"  {finding.path}: {finding.field} names {finding.target}, "
            "but no record in the AC store has that ID"
        )
    print(
        "To fix: restore the named record (or give a record that ID), or remove or repoint "
        "the reference in each file listed above, then `git add` the change."
    )


def main() -> int:
    """Run the check on the commit staged in the current directory.

    Returns:
        0 when nothing is refused, 1 on a refusal, 2 when the store could not be judged.
    """
    try:
        root = Path(_git(None, "rev-parse", "--show-toplevel").strip())
        findings = _refused(root)
    except (CouldNotCheck, PreviousLengthSourceError, OSError) as exc:
        print(f"{_PREFIX} could not check the AC store references: {exc}")
        emit_result(OUTCOME_COULD_NOT_CHECK)
        return 2
    if findings:
        _report(findings)
        emit_result(OUTCOME_REFUSED)
        return 1
    emit_result(OUTCOME_OK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
