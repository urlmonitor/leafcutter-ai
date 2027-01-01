# criterion: DK-900d-1-xi
"""DK-900d-1-xi through a whole planning run, from the installed copy, and in a repository.

The run starts and drives as in production; only the test designer's model is a stubbed claude.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.folder_density.test_dk_900d_1_xi_folder_density import (
    FULL, LIMIT, TEST, _check, _fill, _install, _refusal, _spec,
)
from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_v_planning_run import (
    _to_the_designer,
)

pytestmark = pytest.mark.shared_layout_reader

SHOP = "unit_tests/shop"


def _fill_the_shop(project: Any) -> None:
    """Commit unit_tests/shop full: one of its files tests the source file."""
    _fill(project.workspace, SHOP, LIMIT - 2)
    (project.workspace / SHOP / "test_availability.py").write_text(
        "from shop.availability import availability\n\n\ndef test_stock():\n"
        "    assert availability(1)\n", encoding="utf-8")
    sup.git(project.workspace, "add", "-A")
    sup.git(project.workspace, "commit", "-q", "-m", "a full test folder")


def _placed(folder: str):
    def change(answer: dict, number: int) -> None:
        target = f"{SHOP}/" if number == 1 else folder
        for record in answer["records"]:
            for entry in record["test_spec"]:
                entry["target_dir"] = target

    return change


def test_a_run_gives_a_full_folder_design_back_to_the_designer(project, monkeypatch):
    # covers: DK-900d-1-xi
    # angle: reachability
    _fill_the_shop(project)

    outcome, calls = _to_the_designer(project, monkeypatch, _placed(f"{SHOP}/stock/"))

    assert (outcome.status, outcome.gate and outcome.gate.stage, len(calls)) == (
        "waiting_human", "test_design", 2), project.record().failure
    shown = calls[0]["test_folders"][SHOP]
    assert (shown["files"], shown["may_hold"]) == (LIMIT, LIMIT)
    assert "new folder directly below" in shown["full"]
    assert 'marked "full"' in calls[0]["system"]
    refused = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert f"{SHOP}/" in refused and "test_0" in refused
    assert f"holds {LIMIT} files and may hold {LIMIT}" in refused


def test_a_run_stops_after_the_same_repair_rounds_as_any_refused_design(project, monkeypatch):
    # covers: DK-900d-1-xi
    # angle: discrimination
    _fill_the_shop(project)

    outcome, calls = _to_the_designer(project, monkeypatch, _placed(f"{SHOP}/"))

    assert (outcome.status, len(calls)) == ("failed", 2), project.record().failure


def test_the_installed_copy_holds_what_the_count_runs(install, tmp_path):
    # covers: DK-900d-1-xi
    # angle: deployed
    _fill(tmp_path, FULL, LIMIT)
    script = install / "kernel/standalone_agent/families/planning/design_fields/folder_room.py"
    done = subprocess.run(
        [sys.executable, "-E", "-B", str(script), str(install / "scripts/commit_guardian"),
         str(tmp_path)], input=json.dumps({FULL: 1}), capture_output=True, encoding="utf-8",
        cwd=install, check=False)

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {
        FULL: {"files": LIMIT, "may_hold": LIMIT, "refused": True}}


def test_in_a_repository_the_files_of_the_index_count(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: seam
    _fill(tmp_path, FULL, LIMIT - 1)
    sup.git(tmp_path, "init", "-q")
    sup.git(tmp_path, "add", "--", FULL)
    (tmp_path / FULL / "notes_untracked.py").write_text("x = 1\n", encoding="utf-8")

    _check(monkeypatch, tmp_path, [_spec(FULL)])  # 14 tracked: one more file fits
    sup.git(tmp_path, "add", "--", FULL)
    assert f"holds {LIMIT} files" in str(_refusal(monkeypatch, tmp_path, [_spec(FULL)]))


def test_a_folder_the_commit_check_sets_aside_takes_a_new_file(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: seam
    path = _install(tmp_path) / "scripts" / "commit_guardian" / "commit_guardian.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["folder_density"]["set_aside_locations"] = [{"path": FULL, "ground": "records"}]
    path.write_text(json.dumps(config), encoding="utf-8")
    _fill(tmp_path, FULL, LIMIT)

    _check(monkeypatch, tmp_path, [_spec(FULL)])


def _described(text: str, name: str = TEST) -> dict[str, Any]:
    return {**_spec(FULL, name), "description": text}


def test_the_file_a_description_names_decides(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: boundary
    _fill(tmp_path, FULL, LIMIT)

    _check(monkeypatch, tmp_path, [_described(f"Added to {FULL}/test_filler_1.py.")])
    new = _described(f"New file {FULL}/test_more.py, like {FULL}/test_filler_1.py.",
                     "test_filler_2")
    assert "test_filler_2" in str(_refusal(monkeypatch, tmp_path, [new]))


def test_the_new_files_a_folder_has_no_room_for_are_refused(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: boundary
    _fill(tmp_path, FULL, LIMIT - 1)

    # several tests of one design may share the one new file that still fits
    _check(monkeypatch, tmp_path, [_spec(FULL, "test_a"), _spec(FULL, "test_b")])
    two = [_described(f"New file {FULL}/test_{letter}.py.", f"test_{letter}")
           for letter in ("a", "b")]
    assert f"holds {LIMIT - 1} files" in str(_refusal(monkeypatch, tmp_path, two))


def test_the_new_files_of_all_records_of_a_batch_add_up(tmp_path):
    # covers: DK-900d-1-xi
    # angle: boundary
    from kernel.standalone_agent.families.planning.design_fields import folder_room

    _fill(tmp_path, FULL, LIMIT - 1)
    designed = [(ac_id, {"test_spec": [_spec(FULL, name)]})
                for ac_id, name in (("AC-1", "test_a"), ("AC-2", "test_b"))]
    install = Path(_install(tmp_path))

    assert folder_room.refusals(install, tmp_path, designed[:1]) == []
    faults = folder_room.refusals(install, tmp_path, designed)
    assert [fault.split(":")[0] for fault in faults] == ["AC-1", "AC-2"]
