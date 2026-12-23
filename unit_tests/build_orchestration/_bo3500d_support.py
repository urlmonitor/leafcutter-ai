"""Shared fixtures for the BO-3500d-1 / BO-3500d-1-i buildability-report tests.

Not a test module. Loaded by path (``importlib``) from the test files because
``unit_tests/`` is not itself a package.

Every AC YAML is written with ``yaml.safe_dump`` (fixture-authenticity rule,
never a hand-typed literal).

``install_report_spy`` writes a ``sitecustomize.py`` that wraps
``_fl_backlog_report.build_buildability_report`` in ANY child python process
that inherits the returned env, appending one line to a marker file per call.
That lets a test execute a real production path in a subprocess and assert the
report entry point was (or was never) invoked, without reading source text.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BO_DIR = REPO_ROOT / "scripts" / "build_orchestration"
FAST_LANE_PY = BO_DIR / "fast_lane.py"
REPORT_SUBCOMMAND = "buildability-report"

# (ac_id suffix, work_status, assigned_agent or None, test_required or None)
# Known split over the NOT-YET-DONE backlog: 6 buildable, 4 unbuildable, 3 done.
KNOWN_SPLIT = [
    ("B1", "todo", "python-coder", None),
    ("B2", "todo", "python-coder", None),
    ("B3", "in_progress", "python-coder", None),
    ("B4", "todo", None, None),
    ("B5", "todo", None, None),
    ("B6", "todo", "test-writer", None),
    ("U1", "todo", None, False),
    ("U2", "todo", "python-coder", False),
    ("U3", "todo", "sql-coder", None),
    ("U4", "todo", "no-such-craft-xyz", None),
    ("D1", "done", "sql-coder", None),
    ("D2", "done", None, False),
    ("D3", "done", "python-coder", None),
]
BUILDABLE = 6
UNBUILDABLE = 4
BACKLOG = 10


def ac_dict(ac_id: str, work_status: str = "todo", assigned_agent=None, test_required=None) -> dict:
    data: dict = {
        "id": ac_id,
        "title": f"Synthetic {ac_id}",
        "component": "build-orchestration",
        "level": "L2",
        "status": "active",
        "work_status": work_status,
        "readiness": "approved",
        "priority": "medium",
        "estimated_complexity": "S",
        "depends_on": [],
        "covered_by": [],
        "amended_by": [],
        "implemented_by": [],
        "superseded_by": None,
    }
    if assigned_agent is not None:
        data["assigned_agent"] = assigned_agent
    if test_required is not None:
        data["test_required"] = test_required
    return data


def write_ac(ac_root: Path, ac_id: str, **kw) -> Path:
    sub = ac_root / "synthetic-component"
    sub.mkdir(parents=True, exist_ok=True)
    path = sub / f"{ac_id}.yaml"
    path.write_text(yaml.safe_dump(ac_dict(ac_id, **kw), allow_unicode=True), encoding="utf-8")
    return path


def write_known_split(ac_root: Path) -> None:
    for suffix, ws, agent, tr in KNOWN_SPLIT:
        write_ac(ac_root, f"FLR-{suffix}", work_status=ws, assigned_agent=agent, test_required=tr)


def write_bulk(ac_root: Path, n: int) -> None:
    """*n* not-yet-done, buildable records."""
    for i in range(n):
        write_ac(ac_root, f"FLB-{i:05d}", work_status="todo", assigned_agent="python-coder")


def install_report_spy(tmp: Path) -> tuple[dict, Path]:
    """Return (env, marker_path). Child pythons using env record report calls."""
    shim_dir = tmp / "spy_shim"
    shim_dir.mkdir(parents=True, exist_ok=True)
    marker = tmp / "report_calls.txt"
    (shim_dir / "sitecustomize.py").write_text(
        "import importlib.abc, importlib.machinery, os, sys\n"
        "_MARK = os.environ.get('BO3500D_SPY_MARKER')\n"
        "class _Finder(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name != '_fl_backlog_report' or not _MARK:\n"
        "            return None\n"
        "        spec = importlib.machinery.PathFinder.find_spec(name, path)\n"
        "        if spec is None or spec.loader is None:\n"
        "            return None\n"
        "        orig = spec.loader.exec_module\n"
        "        def exec_module(module):\n"
        "            orig(module)\n"
        "            fn = getattr(module, 'build_buildability_report', None)\n"
        "            if fn is not None:\n"
        "                def wrapper(*a, **k):\n"
        "                    with open(_MARK, 'a') as fh:\n"
        "                        fh.write('call\\n')\n"
        "                    return fn(*a, **k)\n"
        "                module.build_buildability_report = wrapper\n"
        "        spec.loader.exec_module = exec_module\n"
        "        return spec\n"
        "sys.meta_path.insert(0, _Finder())\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(shim_dir), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    env["BO3500D_SPY_MARKER"] = str(marker)
    return env, marker


def spy_calls(marker: Path) -> int:
    if not marker.exists():
        return 0
    return len(marker.read_text(encoding="utf-8").splitlines())


def import_report_module():
    """Import the (not yet existing) report module; ImportError is the RED signal."""
    if str(BO_DIR) not in sys.path:
        sys.path.insert(0, str(BO_DIR))
    import _fl_backlog_report  # noqa: PLC0415

    return _fl_backlog_report
