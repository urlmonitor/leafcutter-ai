"""
MODULE: unit_tests/build_orchestration/_acd_600c_4_helpers.py
GOAL: The shared store shape of the ACD-600c-4 and -4-i tests: branch EPIC-Alpha built
    alpha-02.md (source BO-9100a-2) under the parent chain BO-9100a / BO-9100.

Not a test file (no test_ prefix). Records are written with yaml.safe_dump; covering
tests are real files whose tag is assembled from parts so the repo's own tag scan
never reads a fixture id here. Git, derive and close come from _bo400e3_support.Store.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parent / "workflows"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _bo400e3_support import A02, PR_NEEDED, SCRIPTS, SIGNED, NEEDED, Store, ac_rel  # noqa: E402

BRANCH = "EPIC-Alpha"
GOAL = "BO-9100"
PARENT = "BO-9100a"
DONE_CHILD = "BO-9100a-1"
CRITERION = "BO-9100a-2"
SIBLING = "BO-9100b"

PARENT_FILE = ac_rel(PARENT)
CRITERION_FILE = ac_rel(CRITERION)
GOAL_FILE = ac_rel(GOAL)
THREE = {A02, CRITERION_FILE, PARENT_FILE}


def write_record(store: Store, ac_id: str, level: str, work_status: str, covered_by=()) -> str:
    """Write one criterion record through the real serializer."""
    data = {
        "id": ac_id, "title": f"fixture {ac_id}", "component": "build-orchestration",
        "status": "active", "readiness": "approved", "priority": "medium", "level": level,
        "work_status": work_status, "depends_on": [], "covered_by": list(covered_by),
        "implemented_by": [], "superseded_by": None,
    }
    rel = ac_rel(ac_id)
    store.write(rel, yaml.safe_dump(data, sort_keys=False, default_flow_style=False))
    return rel


def write_proof(store: Store, ac_id: str) -> None:
    """Write a real passing test tagged for *ac_id*."""
    slug = ac_id.lower().replace("-", "_")
    tag = "# " + "covers: " + ac_id
    store.write(f"tests/test_{slug}.py", f"def test_{slug}():\n    {tag}\n    assert True\n")


def alpha_store(
    case: unittest.TestCase, *, done_child: str = "done", refused: bool = False, proven: bool = True
) -> Store:
    """The Given of ACD-600c-4.

    *refused* leaves alpha-02 with pull-request still needed; without *proven* the other child
    has no test.
    """
    s = Store(case)
    s.write("pytest.ini", "[pytest]\n")
    s.write(".gitignore", "__pycache__/\n.pytest_cache/\n")
    s.write_ticket(A02, status="todo", phases=NEEDED, source_ac=CRITERION)
    write_record(s, GOAL, "L0", "todo", [PARENT, SIBLING])
    write_record(s, PARENT, "L1", "todo", [DONE_CHILD, CRITERION])
    write_record(s, DONE_CHILD, "L2", done_child)
    write_record(s, CRITERION, "L2", "todo")
    write_record(s, SIBLING, "L1", "todo")
    if proven:
        write_proof(s, DONE_CHILD)
    write_proof(s, CRITERION)
    s.commit("M0")
    s.push_main()
    s.new_branch(BRANCH)
    s.write_ticket(
        A02, status="todo", phases=PR_NEEDED if refused else SIGNED, source_ac=CRITERION,
        body="reworded",
    )
    s.commit("branch work")
    return s


def slow_rollup(store: Store, write: str | None = None) -> Path:
    """A scripts root whose roll-up command hangs, after closing the record file *write* if given."""
    root = store.scratch / "slow" / "scripts"
    shutil.copytree(SCRIPTS / "build_orchestration", root / "build_orchestration",
                    ignore=shutil.ignore_patterns("__pycache__"))
    store_dir = root / "ac_store"
    store_dir.mkdir()
    shutil.copy(SCRIPTS / "set_ticket_status.py", root)
    # The real single-record closer, reached at its own place.
    real = SCRIPTS / "ac_store" / "mark_ac_done.py"
    (store_dir / "mark_ac_done.py").write_text(
        f"import runpy, sys\nsys.path.insert(0, {str(real.parent)!r})\n"
        f"runpy.run_path({str(real)!r}, run_name='__main__')\n", encoding="utf-8")
    close = ""
    if write:
        path = str(store.repo / write)
        close = (f"p = pathlib.Path({path!r})\n"
                 "p.write_bytes(p.read_bytes().replace(b'work_status: todo', b'work_status: done'))\n")
    (store_dir / "close_finished_parents.py").write_text(
        f"import pathlib, time\n{close}time.sleep(120)\n", encoding="utf-8")
    return root


def run_closer(store: Store, root: Path, seconds: int, *argv: str) -> subprocess.CompletedProcess:
    """Run finalize_closable_set.py of *root* with only *seconds* for the whole command."""
    script = (
        f"import sys\nsys.path.insert(0, {str(root / 'build_orchestration')!r})\n"
        f"import _fcs_parents\n_fcs_parents.COMMAND_SECONDS = {seconds}\n"
        "import finalize_closable_set\nsys.exit(finalize_closable_set.main(sys.argv[1:]))\n"
    )
    return subprocess.run(
        [sys.executable, "-c", script, *argv], cwd=store.scratch, env=store.env,
        capture_output=True, text=True, check=False, timeout=100,
    )


def record_bytes(store: Store) -> dict[str, bytes]:
    """Every ticket and criterion file with its bytes."""
    files = [*(store.repo / "tickets").rglob("*.md"),
             *(store.repo / "docs" / "acceptance-criteria").rglob("*.yaml")]
    return {p.relative_to(store.repo).as_posix(): p.read_bytes() for p in sorted(files)}


def ids(derived: dict) -> list[str]:
    return [r["id"] for r in derived["records"]]


def report_entry(payload: dict, ac_id: str) -> str:
    """The one closure-report line of *ac_id* (whole id, not a prefix), underscores as spaces."""
    lines = [str(e) for e in payload.get("closure_report") or [] if str(e).split(" ")[0] == ac_id]
    assert len(lines) == 1, f"expected one closure report entry for {ac_id}: {payload.get('closure_report')}"
    return lines[0].replace("_", " ")
