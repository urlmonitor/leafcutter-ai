"""
MODULE: kernel.graphs.planning.checks.index
GOAL: Enter drafted product-truth artifacts into the store's index.
BUSINESS CONTEXT: DK-900d-1. The index's artifacts[] list is kept by hand, the store's
    validator requires it to agree with the files, and the standalone authors publish only the
    artifact.
ARCHITECTURE: Works on the trial copy. An existing entry keeps its words; only the fields it
    copies from the artifact follow it.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any

from kernel.graphs.planning import workspace

_INDEX = f"{workspace.TRUTH_ROOT}/index.json"
_KINDS = {".mock.json": "mock_data", ".mockup.json": "mockup", ".flow.json": "flow"}
#: The fields an index entry copies from its artifact.
_COPIED = ("status", "readiness", "version")
_DESCRIBED = ("title", "summary", "component", "kind", "source", "screen", "entities",
              "mock_data_ref")


def _entry(entry: dict[str, Any] | None, data: Mapping[str, Any], kind: str,
           path: str) -> dict[str, Any]:
    """The artifacts[] entry of one drafted product-truth file."""
    if entry is not None:
        return {**entry, **{name: data[name] for name in _COPIED
                            if name in entry and name in data}}
    title = data.get("title") or data.get("name") or str(data["id"]).rpartition("/")[2]
    described = {name: data[name] for name in (*_DESCRIBED, *_COPIED) if name in data}
    return {"id": data["id"], "type": kind, **described, "title": title,
            "summary": data.get("summary") or title, "path": path}


def register(root: Path, targets: Mapping[str, str]) -> None:
    """Enter the drafted artifacts into the index of ``root``."""
    text = workspace.read_text(root / _INDEX)
    if text is None:
        return
    index = json.loads(text)
    entries = index.setdefault("artifacts", [])
    before = json.dumps(entries)
    for path, content in targets.items():
        kind = next((kind for suffix, kind in _KINDS.items() if path.endswith(suffix)), None)
        if kind is None:
            continue
        data = json.loads(content)
        position = next((number for number, entry in enumerate(entries)
                         if entry.get("id") == data["id"] and entry.get("type") == kind), None)
        found = None if position is None else entries[position]
        entry = _entry(found, data, kind, path.removeprefix(f"{workspace.TRUTH_ROOT}/"))
        if position is None:
            entries.append(entry)
        else:
            entries[position] = entry
    if json.dumps(entries) != before:
        workspace.write_text(root / _INDEX,
                             json.dumps(index, indent=2, ensure_ascii=False) + "\n")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Moved out of the check step. (#DK-900d-1)
# ====================================================================
