"""
MODULE: unit_tests/build_orchestration/_bo3500a_1_support.py
GOAL: Shared fixtures for the BO-3500a-1 / -1-i / -1-ii dispatch-plan tests.
BUSINESS CONTEXT: The tests pin a contract that does not exist yet (greenfield):

    scripts/build_orchestration/_fl_dispatch_plan.py exposes

      load_roster(path: Path | None = None) -> dict
          reads config/fast_lane_roster.json (default) -> {"producers": [...],
          "default_producer": str}.
      compute_dispatch_plan(ac_ids, *, ac_root, roster) -> dict
          {"roster": [ids], "default_producer": id,
           "members": [{"ac_id", "craft", "source": "declared"|"default"}]}
          in *ac_ids* order. Never writes.  Returns the refusal shape below
          when a member's craft is not on the roster.
      execute_dispatch_plan(ac_ids, *, ac_root, roster, dispatcher, work_tree,
                            publish=None) -> dict
          success: {"refused": False, "ok": bool,
                    "account": [{"ac_id","craft","source","artifacts",
                                 "artifact_present"}]}
          refusal: {"refused": True, "refusal": {"ac_id","declared_producer",
                    "reason_code"}} -- no "account", no "ok"; the dispatcher
                    and publish are called for NO member.
          ``dispatcher(ac_id, craft, work_tree)`` is called once per member;
          ``artifacts`` are the member's ``declared_files`` paths;
          ``artifact_present`` is True only when the dispatch itself created
          or changed that file under work_tree.

    fast_lane.py gains the CLI subcommand::

      python fast_lane.py dispatch_plan --ac-ids <csv> --ac-root <dir>
                                        [--roster <json>]
      exit 0 + plan JSON, or exit 1 + refusal JSON ({"refused": true, ...}).

ARCHITECTURE: Test-support only (no tests collected). Fixtures are written
    through yaml.safe_dump / json.dump (real serializers).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MODULE_DIR = REPO_ROOT / "scripts" / "build_orchestration"
FAST_LANE_PY = MODULE_DIR / "fast_lane.py"


def producer(craft: str) -> dict:
    """One roster producer entry, shaped per fast_lane_roster.schema.json."""
    return {
        "id": craft,
        "self_name": craft,
        "prompt": f"templates/agents/{craft}.md",
        "proof_obligation": f"proof owed by {craft}",
    }


def make_roster(crafts: list[str], default: str = "python-coder") -> dict:
    return {"producers": [producer(c) for c in crafts], "default_producer": default}


def write_member(
    ac_root: Path,
    ac_id: str,
    *,
    craft: str | None = "unset",
    artifact: str | None = None,
    depends_on: list[str] | None = None,
) -> Path:
    """Write a minimal AC YAML. craft='unset' omits assigned_agent entirely."""
    subdir = ac_root / "test-component"
    subdir.mkdir(parents=True, exist_ok=True)
    data: dict = {
        "id": ac_id,
        "title": f"Synthetic AC {ac_id}",
        "component": "build-orchestration",
        "level": "L2",
        "status": "active",
        "work_status": "todo",
        "readiness": "approved",
        "priority": "medium",
        "estimated_complexity": "S",
        "depends_on": depends_on or [],
        "covered_by": [],
        "amended_by": [],
        "implemented_by": [],
        "superseded_by": None,
    }
    if craft != "unset":
        data["assigned_agent"] = craft
    if artifact is not None:
        data["declared_files"] = [{"path": artifact, "state": "to_be_created"}]
    path = subdir / f"{ac_id}.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def import_plan_module():
    """Import the target module; ImportError is the RED signal."""
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    import _fl_dispatch_plan  # noqa: PLC0415

    return _fl_dispatch_plan


class RecordingDispatcher:
    """Stub dispatcher; records (ac_id, craft) and writes each declared artifact."""

    def __init__(self, ac_root: Path, *, write: bool = True) -> None:
        self.calls: list[tuple[str, str]] = []
        self._ac_root = ac_root
        self._write = write

    def __call__(self, ac_id: str, craft: str, work_tree: Path) -> None:
        self.calls.append((ac_id, craft))
        if not self._write:
            return
        record = yaml.safe_load(
            next(self._ac_root.rglob(f"{ac_id}.yaml")).read_text(encoding="utf-8")
        )
        for entry in record.get("declared_files") or []:
            target = Path(work_tree) / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"produced by {craft}\n", encoding="utf-8")


def run_cli(
    ac_ids: list[str], ac_root: Path, roster_path: Path | None = None
) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable,
        str(FAST_LANE_PY),
        "dispatch_plan",
        "--ac-ids",
        ",".join(ac_ids),
        "--ac-root",
        str(ac_root),
    ]
    if roster_path is not None:
        cmd += ["--roster", str(roster_path)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def write_roster_file(directory: Path, roster: dict) -> Path:
    path = directory / "roster.json"
    path.write_text(json.dumps(roster), encoding="utf-8")
    return path
