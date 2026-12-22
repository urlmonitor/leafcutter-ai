"""Shared fixtures for the BO-3500d-2 / BO-3500d-2-i grouped-report tests.

Not a test module; loaded by path from the test files (``unit_tests/`` is not a
package). Builds on ``_bo3500d_support`` (BO-3500d-1) and, like it, writes every
AC YAML with ``yaml.safe_dump`` (fixture-authenticity rule).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import yaml

_BASE_PATH = Path(__file__).resolve().parent / "_bo3500d_support.py"
if "_bo3500d_support" in sys.modules:
    S = sys.modules["_bo3500d_support"]
else:
    _spec = importlib.util.spec_from_file_location("_bo3500d_support", _BASE_PATH)
    assert _spec is not None and _spec.loader is not None
    S = importlib.util.module_from_spec(_spec)
    sys.modules["_bo3500d_support"] = S
    _spec.loader.exec_module(S)

DEFAULT_ROSTER_PATH = S.REPO_ROOT / "config" / "fast_lane_roster.json"

# Main fixture store (NOT-YET-DONE backlog = 13; hand-computed):
#   buildable   : 3 python-coder + 1 undeclared                      = 4
#   capability_gap / sql-coder      x4  (registered, off-roster)     largest
#   capability_gap / frontend-coder x2  } deliberate tie
#   capability_gap / llm-expert     x2  }
#   unresolvable_craft / no-such-craft-xyz x1
#   done control: 5 sql-coder records that must never be counted.
MAIN_BUILDABLE = 4
MAIN_UNBUILDABLE = 9
MAIN_BACKLOG = 13
MAIN_GROUPS = {
    ("capability_gap", "sql-coder", 4),
    ("capability_gap", "frontend-coder", 2),
    ("capability_gap", "llm-expert", 2),
    ("unresolvable_craft", "no-such-craft-xyz", 1),
}


def put(ac_root: Path, ac_id: str, *, subdir: str = "synthetic-component", work_status: str = "todo", **fields) -> Path:
    """Write one AC record; *fields* may carry malformed values on purpose."""
    data = S.ac_dict(ac_id, work_status=work_status)
    data.update(fields)
    folder = ac_root / subdir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{ac_id}.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def new_root(tmp_path: Path, name: str = "store") -> Path:
    root = tmp_path / name / "docs" / "acceptance-criteria"
    root.mkdir(parents=True)
    return root


def write_main_store(ac_root: Path, *, swap_tie_dirs: bool = False) -> None:
    dir_f, dir_l = ("dir-b", "dir-a") if swap_tie_dirs else ("dir-a", "dir-b")
    for i in range(3):
        put(ac_root, f"GRP-PC{i}", assigned_agent="python-coder")
    put(ac_root, "GRP-UND0")  # undeclared producer: buildable by the standing default
    for i in range(4):
        put(ac_root, f"GRP-SQL{i}", assigned_agent="sql-coder")
    for i in range(2):
        put(ac_root, f"GRP-FE{i}", subdir=dir_f, assigned_agent="frontend-coder")
    for i in range(2):
        put(ac_root, f"GRP-LLM{i}", subdir=dir_l, assigned_agent="llm-expert")
    put(ac_root, "GRP-BAD0", assigned_agent="no-such-craft-xyz")
    for i in range(5):
        put(ac_root, f"GRP-DONE{i}", work_status="done", assigned_agent="sql-coder")


def import_report_module():
    return S.import_report_module()


def group_tuples(report: dict) -> set[tuple]:
    return {(g["reason_code"], g["subject"], g["count"]) for g in report["groups"]}


def ordered_keys(report: dict) -> list[tuple]:
    return [(g["reason_code"], g["subject"], g["count"]) for g in report["groups"]]


def roster_with(extra_craft: str) -> dict:
    roster = json.loads(DEFAULT_ROSTER_PATH.read_text(encoding="utf-8"))
    roster["producers"].append(
        {"id": extra_craft, "self_name": extra_craft, "prompt": f"templates/agents/{extra_craft}.md",
         "proof_obligation": "fixture"}
    )
    return roster
