"""
MODULE: kernel.standalone_agent.parent_lookup
GOAL: Resolve the one parent AC file an assignment names, from the granted read_roots only,
    confirm its own ancestor chain actually exists, and read its component identity so
    proposals inherit it rather than a hardcoded value.
BUSINESS CONTEXT: DK-700a-1 names the parent L1 (and, through it, its own L0) as required
    source references; DK-700a-4 requires every proposed file to carry valid parent links,
    which in turn requires the parent's own component/components/example_product fields and
    a parent file that is not itself a dangling or mismatched reference. DK-900d-1-ii also
    reads the parent's stored children and the stored requirements a request names.
ARCHITECTURE: Reads only docs/acceptance-criteria/**/<id>.yaml through
    kernel.standalone_agent.paths' containment checks; each file read is charged to the run's
    ReadLedger. Never invents a component value or an ancestor that is not on disk.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace
from kernel.standalone_agent.read_budget import ReadLedger

_AC_STORE_ROOT = "docs/acceptance-criteria"

#: A run of the characters a requirement id is made of, inside free text.
_WORD = re.compile(r"[A-Za-z0-9-]+")

#: Stands between the heading and the drafts of a revising step's goal. The route that writes the goal
#: takes this control character out of every value, so no text from outside can start the drafts.
DRAFTS_MARK = "\x1e"

_RECORD_FIELDS = ("id", "level", "title", "work_status", "criteria")


@dataclass(frozen=True)
class ParentMeta:
    """The parent AC's identity fields a proposed child file must inherit."""

    id: str
    component: str
    components: list[str]
    example_product: str | None
    title: str = ""
    """The parent L1's own title. A live provider is grounded in this, never guesses it."""
    criteria: str = ""
    """The parent L1's own criteria prose. Supplied to a live provider as context."""
    last_child: int = 0
    """The highest number a stored child of the parent carries; new children follow it."""


@dataclass(frozen=True)
class RequestDetail:
    """What a flow-less request is answered from: the parent and the stored requirements around it."""

    parent: ParentMeta
    children: dict[str, dict[str, Any]]
    """Every stored requirement below the parent, by id."""
    named: dict[str, dict[str, Any]]
    """Every other stored requirement the request names by id."""


def _store_root(workspace: Path, read_roots: list[str]) -> Path:
    """Resolve and confirm the AC store root is within the granted read_roots."""
    store_root = resolve_in_workspace(workspace, _AC_STORE_ROOT, label="AC store")
    ensure_within_read_roots(workspace, store_root, read_roots, label="AC store")
    return store_root


def _load_ac_file(store_root: Path, ac_id: str, ledger: ReadLedger) -> dict[str, Any]:
    """Find, read and self-check exactly one AC file by id under the store root."""
    matches = sorted(store_root.rglob(f"{ac_id}.yaml"))
    if len(matches) != 1:
        fail_admission(
            f"'{ac_id}' must resolve to exactly one file under {_AC_STORE_ROOT} "
            f"(found {len(matches)})"
        )
    if not matches[0].resolve().is_relative_to(store_root):
        fail_admission(f"AC {ac_id} resolves outside the consumer store")
    ledger.charge(f"AC '{ac_id}'")
    try:
        data = yaml.safe_load(matches[0].read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        fail_admission(f"'{ac_id}' is unreadable or corrupt: {exc}")
    if not isinstance(data, dict) or data.get("id") != ac_id:
        fail_admission(f"'{ac_id}' does not match the file's own id")
    return data


def _check_registration(store_root: Path, parent_id: str, component: str, ledger: ReadLedger) -> None:
    """Verify that the parent belongs to a registered component in this consumer."""
    index_path = resolve_in_workspace(store_root, "index.yaml", label="AC index")
    ledger.charge("AC index")
    try:
        index = yaml.safe_load(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        fail_admission(f"Cannot read index.yaml: {exc}")
    if not isinstance(index, dict) or not isinstance(index.get("components"), list) or not any(
        isinstance(item, dict) and item.get("id") == component
        and item.get("prefix") == parent_id.partition("-")[0]
        for item in index.get("components", [])
    ):
        fail_admission(f"AC index.yaml does not register the component for '{parent_id}'")


def _last_child(store_root: Path, parent_id: str) -> int:
    """Return the highest number among the stored children of a parent, 0 without any."""
    named = re.compile(rf"{re.escape(parent_id)}-(\d+)(?:-[a-z]+)?")
    found = (named.fullmatch(path.stem) for path in store_root.rglob(f"{parent_id}-*.yaml"))
    return max((int(match.group(1)) for match in found if match), default=0)


def load_parent_meta(
    workspace: Path, parent_id: str, read_roots: list[str], ledger: ReadLedger,
) -> ParentMeta:
    """Find, read and validate the parent AC file and its own ancestor chain.

    Args:
        workspace: The consumer workspace root (already resolved).
        parent_id: The parent AC id the assignment names (e.g. 'UXP-920a').
        read_roots: The role_policy.read_roots the caller granted for this run.
        ledger: The run's read budget; charged once per AC file read (parent and ancestors).

    Returns:
        ParentMeta: The parent's id, component, components and example_product.

    Raises:
        AdmissionError: If the AC store root is not granted, the parent (or an ancestor it
            depends_on) cannot be found uniquely, or it is missing required fields.
    """
    store_root = _store_root(workspace, read_roots)
    if not store_root.is_dir():
        fail_admission(f"parent '{parent_id}' not found: {_AC_STORE_ROOT} does not exist")

    data = _load_ac_file(store_root, parent_id, ledger)
    if not isinstance(data.get("component"), str) or not isinstance(data.get("components"), list):
        fail_admission(f"parent '{parent_id}' is missing required component/components fields")
    ancestor_id = re.sub("[a-z]+$", "", parent_id)
    if (data.get("level") != "L1" or not isinstance(data.get("depends_on"), list)
            or ancestor_id not in data["depends_on"]):
        fail_admission(f"Expected L1 '{parent_id}' linked to L0 '{ancestor_id}'")
    ancestor = _load_ac_file(store_root, ancestor_id, ledger)
    if (ancestor.get("level") != "L0" or not isinstance(ancestor.get("covered_by"), list)
            or parent_id not in ancestor["covered_by"]):
        fail_admission(f"Invalid L0 link to {parent_id}")

    _check_registration(store_root, parent_id, data["component"], ledger)
    return ParentMeta(
        id=parent_id,
        component=data["component"],
        components=list(data["components"]),
        example_product=data.get("example_product"),
        title=data.get("title", ""),
        criteria=data.get("criteria", ""),
        last_child=_last_child(store_root, parent_id),
    )


def _summary(data: dict[str, Any]) -> dict[str, Any]:
    """Keep the id, level, title, work status and criteria of one stored record."""
    return {key: data.get(key) for key in _RECORD_FIELDS}


def _named_ids(request: str, stored: set[str]) -> list[str]:
    """Return the stored ids the request names, in the order it names them.

    The ids have many forms, so none is assumed: of each word the longest leading part that
    is a stored id counts, which keeps the id in 'DK-100a-1-style'.
    """
    found: dict[str, None] = {}
    for word in _WORD.findall(request):
        parts = word.split("-")
        for length in range(len(parts), 1, -1):
            candidate = "-".join(parts[:length])
            if candidate in stored:
                found[candidate] = None
                break
    return list(found)


def load_request(
    workspace: Path, parent_id: str, goal: str, read_roots: list[str], ledger: ReadLedger,
) -> RequestDetail:
    """Read the parent, every stored requirement below it and every one the goal names.

    An id in the goal that is not stored is left out, never an error; each read is charged
    to the ledger.

    Args:
        workspace: The consumer workspace root (already resolved).
        parent_id: The parent AC id the assignment names.
        goal: The request text; ids found in it name stored requirements to read.
        read_roots: The role_policy.read_roots the caller granted for this run.
        ledger: The run's read budget.

    Returns:
        RequestDetail: The parent, its stored children and the other named records.

    Raises:
        AdmissionError: If the parent cannot be resolved or a stored file is unreadable.
    """
    parent = load_parent_meta(workspace, parent_id, read_roots, ledger)
    store_root = _store_root(workspace, read_roots)
    below = re.compile(rf"{re.escape(parent_id)}-\d[a-z0-9-]*")
    children = {}
    for path in sorted(store_root.rglob(f"{parent_id}-*.yaml")):
        if below.fullmatch(path.stem):
            children[path.stem] = _summary(_load_ac_file(store_root, path.stem, ledger))
    stored = {path.stem for path in store_root.rglob("*-*.yaml") if path.stem[:1].isupper()}
    named = {
        ac_id: _summary(_load_ac_file(store_root, ac_id, ledger))
        for ac_id in _named_ids(goal.partition(DRAFTS_MARK)[0], stored)
        if ac_id != parent_id and ac_id not in children
    }
    return RequestDetail(parent=parent, children=children, named=named)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 [python-coder]: ParentMeta now also carries the parent L1's
#   own title and criteria, so a live provider can be grounded in the real
#   parent instead of guessing it. (#DK-700a-2-ii)
# - 2026-12-25 [python-coder]: ParentMeta carries the highest stored child number, so a
#   proposal never takes a stored child's id. (#DK-900d-1)
# - 2026-12-28 [python-coder]: RequestDetail and load_request read the stored requirements
#   below the parent and those the request names. (#DK-900d-1-ii)
# - 2026-12-28 [python-coder]: Named ids are matched against the stored ids, not a pattern of
#   their own; children of every id form are read; DRAFTS_MARK lives here. (#DK-900d-1-ii)
# ====================================================================
