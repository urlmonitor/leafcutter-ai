"""
MODULE: unit_tests/ac_store/test_acd_2500c_1_ii.py
COVERS: ACD-2500c-1-ii
GOAL: A test design may name a folder that does not exist yet when the record's declared files hold a
    to_be_created file directly in it. Every other missing folder stays `missing-dir`.
BUSINESS CONTEXT: Planning run gr-plan-37006868 declared a new test file in a new folder and was refused
    for naming that folder; the author then wrote a wrong existing folder into the design.
ARCHITECTURE: The family runs through the real CLI (in process, once as a subprocess) on temporary
    stores; record and store builders come from test_acd_2500c_1_i.py.
NEGATIVE-ROW CONTROLS: a "no finding" claim shares its store with a record that must be refused.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _rule_check_fixtures import check_store, cli_argv, findings_for, run_cli_subprocess  # noqa: E402
from test_acd_2500c_1_i import (  # noqa: E402
    CLAUSES, FAMILY, NEW, STAGE, build, design, entry, family, one_finding, run,
)

FOLDER = "tests/kernel/integration/build_run/reachability"
NEW_TEST = f"{FOLDER}/test_reachability_in_green_gate.py"


def announced(*paths, state="to_be_created"):
    """Declared files with NEW (the code file of the fixtures) and `paths` in `state`."""
    return [{"path": NEW, "state": "to_be_created"}, *({"path": path, "state": state} for path in paths)]


def folder_design(record_id, folder, declared, to_be_created=False):
    """A one-entry design whose test lies in `folder`; its code file exists."""
    item = entry("test_new", CLAUSES[0], target_dir=folder, to_be_created=to_be_created)
    return design(record_id, [item], clauses=CLAUSES[:1], declared=declared)


def test_a_folder_announced_by_a_declared_new_file_is_accepted(tmp_path):
    # covers: ACD-2500c-1-ii
    # angle: criterion
    """The new folder is accepted, written with or without its closing slash; the same record with one
    letter of the folder wrong is refused."""
    store = build(
        tmp_path,
        folder_design("ZZG-100", f"{FOLDER}/", announced(NEW_TEST)),
        folder_design("ZZG-101", FOLDER, announced(NEW_TEST)),
        folder_design("ZZG-102", "tests/kernel/integration/build_run/reachabilty/", announced(NEW_TEST)),
    )

    _, report = run(store)

    assert family(report, "ZZG-100") == []
    assert family(report, "ZZG-101") == []
    finding = one_finding(report, "ZZG-102", "missing-dir")
    assert finding["detail"]["path"] == "tests/kernel/integration/build_run/reachabilty"


@pytest.mark.parametrize("declared_path", [f"{FOLDER}/deeper/test_new.py", f"{FOLDER}_old/test_new.py"])
def test_a_new_file_elsewhere_does_not_announce_the_folder(tmp_path, declared_path):
    # covers: ACD-2500c-1-ii
    # angle: boundary
    """A new file in a subfolder of the named folder, or in one whose name only starts the same, does not
    announce it: the test would not lie where the file list says."""
    store = build(tmp_path, folder_design("ZZG-101", f"{FOLDER}/", announced(declared_path)))

    code, report = run(store)

    assert one_finding(report, "ZZG-101", "missing-dir")["detail"]["path"] == FOLDER
    assert code != 0


def test_the_entry_flag_alone_does_not_announce_the_folder(tmp_path):
    # covers: ACD-2500c-1-ii
    # angle: failure
    """The entry says to_be_created, but the declared files name no file in the folder."""
    store = build(tmp_path, folder_design("ZZG-101", f"{FOLDER}/", announced(), to_be_created=True))

    code, report = run(store)

    assert one_finding(report, "ZZG-101", "missing-dir")["detail"]["path"] == FOLDER
    assert code != 0


def test_a_file_declared_as_existing_does_not_announce_the_folder(tmp_path):
    # covers: ACD-2500c-1-ii
    # angle: failure
    """A declared file with state `existing` is no announcement. (The record check refuses the absent file
    as well, so the store is read without the foreign-finding guard of `run`.)"""
    store = build(tmp_path, folder_design("ZZG-101", f"{FOLDER}/", announced(NEW_TEST, state="existing")))

    _, report = check_store(store, stage=STAGE)

    assert one_finding(report, "ZZG-101", "missing-dir")["detail"]["path"] == FOLDER


@pytest.mark.parametrize("flagged", [True, False])
def test_without_declared_files_a_new_folder_is_refused(tmp_path, flagged):
    # covers: ACD-2500c-1-ii
    # angle: boundary
    """Without declared files nothing announces the folder, whatever the entry's own flag says."""
    store = build(tmp_path, folder_design("ZZG-101", f"{FOLDER}/", None, to_be_created=flagged))

    code, report = run(store)

    assert one_finding(report, "ZZG-101", "missing-dir")["detail"]["path"] == FOLDER
    assert code != 0


def test_acd_2500c_1_ii_reachable_from_entry_point(tmp_path):
    # covers: ACD-2500c-1-ii
    # angle: reachability
    """The command a planning run starts: exit 0 and `passed` for the announced folder, a refusal naming the
    folder once the file list no longer announces it."""
    good = build(tmp_path / "good", folder_design("ZZG-100", f"{FOLDER}/", announced(NEW_TEST)))
    bad = build(tmp_path / "bad", folder_design("ZZG-101", f"{FOLDER}/", announced()))

    passed = run_cli_subprocess(cli_argv(good, stage=STAGE), cwd=good.repo_root)
    failed = run_cli_subprocess(cli_argv(bad, stage=STAGE), cwd=bad.repo_root)

    assert passed.exit_code == 0 and passed.report["verdict"] == "passed", passed.report["findings"]
    assert FAMILY in passed.report["family_counts"]
    assert failed.exit_code != 0 and failed.report["verdict"] == "failed"
    assert [f["detail"]["path"] for f in findings_for(failed.report, "ZZG-101", FAMILY)] == [FOLDER]
