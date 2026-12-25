"""
MODULE: kernel.graphs.planning.checks.tree_limits
GOAL: Ask the repository's tree limits (check_ac_limits) about a workspace and print the answer
    as JSON: the violations around named records, or the room an L1 has.
BUSINESS CONTEXT: DK-900d-1. The route holds a plan to the same child limits the commit check
    holds, before the person is asked and before an author is paid.
ARCHITECTURE: Run as its own process: <hook folder> <workspace> <record id>... , or
    <hook folder> <workspace> --room [<L1 id>]. The rule and its numbers stay in the installed
    hook. The hook's own command line is not used because it matches staged paths against
    native ones, which finds nothing on Windows. A crash is a non-zero exit, which the caller
    turns into a failed check.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


def _violations(limits: Any, store: Path, record_ids: list[str]) -> dict[str, Any]:
    """The broken limits of the tree around the named records."""
    nodes = limits._load_ac_store(store)
    violations, _ = limits._check_limits(
        nodes, limits._build_children_map(nodes), set(record_ids))
    return {"violations": [
        {"parent": item.parent_id, "child_level": item.child_level,
         "children": item.child_count, "limit": item.limit} for item in violations]}


def _room(limits: Any, store: Path, parent: str) -> dict[str, Any]:
    """The L2 limit of one L1 and how many of its stored children count against it."""
    limit, children = limits._MAX_CHILDREN["L1"], 0
    if not parent:
        return {"limit": limit, "children": children}
    store_ids = {path.stem for path in store.rglob("*.yaml")}
    for path in sorted(store.rglob(f"{parent}*.yaml")):
        data = limits._load_yaml_data(path) or {}
        record_id = str(data.get("id"))
        if record_id == parent:
            node = limits.AcNode(parent, "L1", child_limit_override=(
                limits._parse_child_limit_override(data.get("child_limit_override"))))
            limit, _ = limits._resolve_effective_limit(node, limit)
        elif limits._derive_parent_id(record_id) == parent and not limits.is_retired_record(
                {"id": record_id, "status": str(data.get("status", "active")),
                 "superseded_by": data.get("superseded_by")}, store_ids):
            children += 1
    return {"limit": limit, "children": children}


def main(argv: list[str]) -> int:
    """Print the answer to one question about the tree."""
    hooks, root, *rest = argv
    sys.path.insert(0, hooks)
    import check_ac_limits as limits  # noqa: PLC0415  (found through sys.path)

    store = Path(root) / "docs" / "acceptance-criteria"
    if rest[:1] == ["--room"]:
        answer = _room(limits, store, rest[1] if len(rest) > 1 else "")
    else:
        answer = _violations(limits, store, rest)
    sys.stdout.write(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Tree limits of the check step and the room of an L1.
#   (#DK-900d-1)
# ====================================================================
