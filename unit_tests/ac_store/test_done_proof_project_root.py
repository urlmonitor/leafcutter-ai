"""
MODULE: unit_tests/ac_store/test_done_proof_project_root.py
COVERS: BO-2900a-3

GOAL: The done check judges the checkout that holds the tests, also when the
record store lies elsewhere. A build run passes a store copy from its run
folder; the common parent of that copy and the test root is then the folder of
all workspaces, so the check searched every neighbouring checkout and could
judge a neighbour's file of the same name.

Layout used below (sorted so that the neighbour is found first)::

    tmp_path/a_neighbour/   another checkout with a module of the same name
    tmp_path/m_run/store/   the record store, outside every checkout
    tmp_path/z_workspace/   the checkout that holds the tests
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))

from done_proof import (  # noqa: E402
    _find_no_entry_point_unit,
    _infer_project_root,
    _resolve_candidate_unit,
    verify_done_eligible,
)

_FAST_LANE = _REPO_ROOT / "scripts" / "build_orchestration" / "fast_lane.py"
_AC_ID = "ZZ-90811a-1"
_UNIT = "zz_checkout_unit"
_PLAIN_UNIT = "def do_thing():\n    return 42\n"
_UNIT_WITH_MAIN = _PLAIN_UNIT + '\n\nif __name__ == "__main__":\n    do_thing()\n'


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _make_checkout(root: Path, *, git: str = "dir") -> Path:
    """Mark *root* as a checkout; ``git="file"`` is the git-worktree shape."""
    root.mkdir(parents=True, exist_ok=True)
    if git == "file":
        _write(root / ".git", "gitdir: /elsewhere/.git/worktrees/lane\n")
    else:
        (root / ".git").mkdir(exist_ok=True)
    return root


def _write_record(store: Path) -> Path:
    record = {
        "id": _AC_ID,
        "title": f"Fixture record for {_AC_ID}",
        "component": "build-orchestration",
        "components": ["build_orchestration"],
        "status": "active",
        "work_status": "todo",
        "readiness": "approved",
        "priority": "medium",
        "criteria": "Given a unit\nWhen it is checked\nThen it is eligible\n",
    }
    return _write(store / f"{_AC_ID}.yaml", yaml.safe_dump(record, sort_keys=False))


def _write_linked_test(test_root: Path) -> Path:
    """A passing covers-tagged test whose import is resolved by searching."""
    return _write(
        test_root / "test_zz_linked.py",
        "import sys\n"
        "from pathlib import Path\n"
        # Not a literal path, so the check cannot shortcut the search.
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))\n"
        f"from {_UNIT} import do_thing\n\n\n"
        "def test_fixture_unit():\n"
        f"    # covers: {_AC_ID}\n"
        "    assert do_thing() == 42\n",
    )


def _outside_store_layout(
    base: Path, *, git: str = "dir", neighbour_source: str = _PLAIN_UNIT
) -> tuple[Path, Path, Path]:
    """Return (workspace, store, linked test) with the store outside it."""
    neighbour = _make_checkout(base / "a_neighbour")
    _write(neighbour / "src" / f"{_UNIT}.py", neighbour_source)
    workspace = _make_checkout(base / "z_workspace", git=git)
    _write(workspace / "src" / f"{_UNIT}.py", _PLAIN_UNIT)
    store = base / "m_run" / "store"
    _write_record(store)
    linked = _write_linked_test(workspace / "tests")
    return workspace, store, linked


def _exempt_in(workspace: Path) -> None:
    entry = {
        "item": f"src/{_UNIT}.py",
        "kind": "unit",
        "reason": "fixture unit with no entry point of its own",
        "recorded": "2026-12-28",
        "recorded_by": "test-writer-fixture",
    }
    _write(
        workspace / "config" / "reachability_exemptions.yaml",
        yaml.safe_dump({"exemptions": [entry]}, sort_keys=False),
    )


@pytest.mark.parametrize("git", ["dir", "file"], ids=["clone", "git-worktree"])
def test_store_outside_checkout_searches_only_the_test_roots_checkout(
    tmp_path: Path, git: str
) -> None:
    # covers: BO-2900a-3
    # angle: boundary
    workspace, store, linked = _outside_store_layout(tmp_path, git=git)
    test_root = workspace / "tests"
    # Audit events see every folder listing (rglob, os.walk, iterdir alike).
    listed: list[Path] = []
    recording = True

    def _record_listing(event: str, args: tuple) -> None:
        if recording and event in ("os.scandir", "os.listdir"):
            if not isinstance(args[0], int):  # an open folder handle has no path
                listed.append(Path(os.fsdecode(args[0] or ".")).resolve())

    sys.addaudithook(_record_listing)  # cannot be removed, only switched off

    try:
        project_root = _infer_project_root(store, test_root)
        assert project_root == workspace.resolve()

        resolved = _resolve_candidate_unit(_UNIT, linked, project_root, test_root)
        assert resolved == workspace.resolve() / "src" / f"{_UNIT}.py"

        unit = _find_no_entry_point_unit([{"file": str(linked)}], project_root, test_root)
        assert Path(unit).as_posix() == f"src/{_UNIT}.py"
    finally:
        recording = False
    assert listed, "the module can only be found by a search in this layout"
    outside = [p for p in listed if not p.is_relative_to(workspace.resolve())]
    assert outside == [], f"searched outside the checkout: {outside}"


def test_neighbours_way_in_does_not_vouch_for_the_workspace_unit(
    tmp_path: Path,
) -> None:
    # covers: BO-2900a-3
    # angle: failure
    workspace, store, _ = _outside_store_layout(
        tmp_path, neighbour_source=_UNIT_WITH_MAIN
    )

    verdict = verify_done_eligible(
        _AC_ID, ac_root=store, test_root=workspace / "tests"
    )

    assert verdict["eligible"] is False, f"judged the neighbour's file: {verdict}"
    assert verdict["refusal_cause"] == "no_entry_point_reaches_code", verdict
    assert Path(verdict["unit"]).as_posix() == f"src/{_UNIT}.py", verdict


def test_mark_done_with_outside_store_reads_the_workspaces_exemptions(
    tmp_path: Path,
) -> None:
    # covers: BO-2900a-3
    # angle: reachability
    workspace, store, _ = _outside_store_layout(tmp_path)
    _exempt_in(workspace)

    run = subprocess.run(
        [
            sys.executable, str(_FAST_LANE), "mark_done",
            "--ac-ids", _AC_ID,
            "--ac-root", str(store),
            "--test-root", str(workspace / "tests"),
        ],
        cwd=str(workspace), capture_output=True, text=True, timeout=240, check=False,
    )

    assert run.returncode == 0, f"{run.stdout}\n{run.stderr}"
    payload = json.loads(run.stdout.strip().splitlines()[-1])
    assert payload["marked_done"] == [_AC_ID], payload
    record = yaml.safe_load((store / f"{_AC_ID}.yaml").read_text(encoding="utf-8"))
    assert record["work_status"] == "done"


@pytest.mark.parametrize(
    ("checkout", "store_rel", "tests_rel", "expected_rel"),
    [
        (".", "docs/acceptance-criteria", "tests", "."),
        # The store is inside the checkout: the common parent still wins.
        (".", "sub/store", "sub/tests", "sub"),
        (None, "docs/acceptance-criteria", "tests", "."),
        (None, "../m_run/store", "tests", ".."),
    ],
    ids=["store-inside", "store-inside-subfolder", "no-git", "no-git-store-outside"],
)
def test_other_layouts_keep_the_common_parent(
    tmp_path: Path,
    checkout: str | None,
    store_rel: str,
    tests_rel: str,
    expected_rel: str,
) -> None:
    # covers: BO-2900a-3
    # angle: boundary
    assert not any((p / ".git").exists() for p in (tmp_path, *tmp_path.parents))
    project = tmp_path / "project"
    store = project / store_rel
    test_root = project / tests_rel
    store.mkdir(parents=True)
    test_root.mkdir(parents=True)
    if checkout is not None:
        _make_checkout(project / checkout)

    assert _infer_project_root(store, test_root) == (project / expected_rel).resolve()
