"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_ii_unreadable
GOAL: Red-first tests of DK-900e-2-ii: a run whose record is broken is listed as unreadable.
BUSINESS CONTEXT: A broken record must never make a run vanish or the list fail.
ARCHITECTURE: Real run folders; the run.json of one is cut off, emptied or removed.
"""

from __future__ import annotations

import logging
from pathlib import Path

from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_list._reading import entries
from tests.kernel.run_list_support import make_install, snapshot, write_run
from kernel.contracts.enums import RunStatus

GOOD = "gr-build-0301"
BROKEN = "gr-plan-0207"


def _cut_off(log_root: Path, run_id: str) -> Path:
    """Write a run and cut its run.json off in the middle; return the run folder."""
    run_dir = write_run(log_root, run_id, RunStatus.RUNNING).run_dir(run_id)
    path = run_dir / "run.json"
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    return run_dir


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Return (install, log_root, broken run folder) with one good and one broken run."""
    install, log_root = make_install(tmp_path)
    write_run(log_root, GOOD, RunStatus.COMPLETED)
    return install, log_root, _cut_off(log_root, BROKEN)


def test_readable_run_is_listed_completed_next_to_a_broken_neighbour(tmp_path, capsys):
    # covers: DK-900e-2-ii
    # angle: criterion
    install, _, _ = _fixture(tmp_path)
    good = entries(install, capsys)[GOOD]
    assert good["status"] == "completed"
    assert good["markers"] == [], "a readable entry carries an empty marker list"


def test_cut_off_run_record_is_listed_unreadable_naming_the_record(tmp_path, capsys, caplog):
    # covers: DK-900e-2-ii
    # angle: criterion
    install, log_root, _ = _fixture(tmp_path)
    write_run(log_root, "gr-empty", RunStatus.RUNNING)
    (log_root / "runs" / "gr-empty" / "run.json").write_bytes(b"")
    (log_root / "runs" / "gr-no-record").mkdir()
    broken = (BROKEN, "gr-empty", "gr-no-record")

    with caplog.at_level(logging.WARNING):
        listed = entries(install, capsys)

    assert set(listed) == {GOOD, *broken}
    for run_id in broken:
        entry = listed[run_id]
        assert entry["markers"] == ["unreadable"], run_id
        assert entry["status"] is None, run_id
        assert entry["reason"]["code"], run_id
        text = entry["reason"]["text"].replace("\\", "/")
        assert f"runs/{run_id}/run.json" in text, run_id
        assert log_root.as_posix() not in text, "the file is named relative to the run root"
        assert any(r.levelno >= logging.WARNING and run_id in r.getMessage()
                   for r in caplog.records), f"no warning for {run_id}"
    store = FileRunStore(log_root)
    assert store.list_run_dirs() == sorted((GOOD, *broken))
    assert "gr-no-record" not in store.list_run_ids(), "list_run_ids keeps its meaning"


def test_listing_writes_nothing_to_the_unreadable_run_directory(tmp_path, capsys):
    # covers: DK-900e-2-ii
    # angle: criterion
    install, _, run_dir = _fixture(tmp_path)
    before = snapshot(run_dir)
    listed = entries(install, capsys)
    assert listed[BROKEN]["markers"] == ["unreadable"]
    assert snapshot(run_dir) == before
    assert not (run_dir / "run.lock").exists()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [test-writer]: Red-first tests from the test design. (#DK-900e-2-ii)
# ====================================================================
