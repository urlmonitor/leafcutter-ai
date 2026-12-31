"""
MODULE: scripts/ac_store/_work_status_lookup.py
GOAL: Look up one AC's work_status from its own record, without parsing the whole store.
BUSINESS CONTEXT: DK-900b-1. After a failing test the AC enforcement plugin parsed every record of
    the store; in a build run that took longer than the gate's time limit, so correct tests got no
    outcome. Only the cost changes: the decision for each test stays the same.
ARCHITECTURE: Sibling of ``pytest_ac_enforcement``. ``cache_for`` answers ``{ac_id: work_status}``
    from the one file ``<ac_id>.yaml``. When there is not exactly one such file, or it cannot be
    read or parsed, is no mapping, or holds another id, the answer is the caller's whole-store
    mapping (``test_enforcement.build_ac_work_status_cache``). File names are listed once per
    process; no record is opened to list them.

    One accepted difference from the whole-store read: when exactly one ``<ac_id>.yaml`` exists and a
    file under a DIFFERENT name carries the same id, ``<ac_id>.yaml`` now wins (before, the last
    path in sorted order won). The commit check ``check-identifier-uniqueness``
    (``check_identifier_uniqueness.py``, GE-122) refuses a change that gives two records one id.
"""

from __future__ import annotations

import functools
import os
import sys
from collections.abc import Callable
from pathlib import Path

import yaml


@functools.lru_cache(maxsize=None)
def _files_by_name(ac_root: str) -> dict[str, list[Path]]:
    """Return ``{file name: paths}`` for every entry under *ac_root*, listed once per process."""
    found: dict[str, list[Path]] = {}
    for folder, folders, files in os.walk(ac_root):
        for name in (*folders, *files):
            found.setdefault(name, []).append(Path(folder, name))
    return found


@functools.lru_cache(maxsize=None)
def _own_record(ac_id: str, ac_root: str) -> dict[str, str] | None:
    """Return ``{ac_id: work_status}`` from ``<ac_id>.yaml``, or ``None`` when that file cannot answer.

    Args:
        ac_id: The AC id a covers tag names.
        ac_root: Root directory of the AC YAML store.

    Returns:
        The one-entry mapping (an absent work_status is ``""``), or ``None`` when the whole store
        has to be read instead.
    """
    paths = _files_by_name(ac_root).get(f"{ac_id}.yaml", [])
    if len(paths) != 1:
        return None
    try:
        # The pure-Python loader on purpose, as in test_enforcement.build_ac_work_status_cache
        # (loader-audit, TQ-600a-11 fix-pass, 2026-10-07): this work_status decides whether a
        # failing test BLOCKS the CI run or is merely reported, a guardrail decision point.
        with open(paths[0], encoding="utf-8") as fh:
            data = yaml.load(fh, Loader=yaml.SafeLoader)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        print(f"WARNING: _work_status_lookup: cannot read {paths[0]}, reading the whole store: {exc}",
              file=sys.stderr)
        return None
    if not isinstance(data, dict) or str(data.get("id")) != ac_id:
        return None
    work_status = data.get("work_status")
    return {ac_id: "" if work_status is None else str(work_status)}


def cache_for(ac_id: str, ac_root: Path, whole_store: Callable[[], dict[str, str]]) -> dict[str, str]:
    """Return the work_status mapping that decides *ac_id*.

    Args:
        ac_id: The AC id a covers tag names.
        ac_root: Root directory of the AC YAML store.
        whole_store: Builds (once) the mapping of every record; called only when needed.

    Returns:
        A mapping that holds *ac_id* exactly when the store holds it.
    """
    own = _own_record(ac_id, str(ac_root))
    return whole_store() if own is None else own


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: One record is read per lookup, the whole store only as the fallback. (#TICKETLESS reason=dk-900b-1-build-run-gate-verdict)
