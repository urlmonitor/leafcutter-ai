"""
MODULE: unit_tests/ac_store/test_acs_1800b_2.py
GOAL: Red tests for ACS-1800b-2 - the new content must read back as the intended
    record BEFORE it replaces the original (KI-ACS-017).

Fixture: frozen real record GE-123a-4, LF and CRLF.  Candidate tampering reaches
the real command through the test-owned seam runner (CANDIDATE_HOOK).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import NAMES, listing, run_cli, run_seamed, set_args  # noqa: E402
from _ac_record_parity import assert_parity  # noqa: E402
from _ac_record_support import REPO_ROOT, SCRIPTS_AC_STORE, answer_of, one_record  # noqa: E402

CUT_OFF = {"seam": "candidate_hook", "kind": "cut_off", "key": "amended_by"}
RETITLE = {"seam": "candidate_hook", "kind": "change_title"}
NOTES = set_args("GE-123a-4", "notes", "a new note")


@pytest.mark.parametrize("name", NAMES)
def test_cut_off_candidate_is_reported_failed_because_it_did_not_read_back(tmp_path, name):
    # covers: ACS-1800b-2
    # angle: reachability
    """AC-2: refused_candidate_check, reason says the content did not read back as a valid record, non-zero exit."""
    one_record(tmp_path, "GE-123a-4", name)
    proc = run_seamed(tmp_path, [CUT_OFF], *NOTES)
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_candidate_check", answer
    assert "read back" in answer["reason"].lower(), answer
    assert proc.returncode != 0


@pytest.mark.parametrize("name", NAMES)
def test_cut_off_candidate_never_reaches_the_record(tmp_path, name):
    # covers: ACS-1800b-2
    # angle: discrimination
    """AC-2: bytes and directory listing unchanged, so the check ran before the swap.

    Wrong versions caught: revert the fix; run the read-back check after the swap
    instead of before it; write the temporary file before checking the candidate.
    """
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    before = listing(path.parent)
    answer = answer_of(run_seamed(tmp_path, [CUT_OFF], *NOTES))
    assert answer["outcome"] == "refused_candidate_check", answer
    assert path.read_bytes() == raw
    assert listing(path.parent) == before


@pytest.mark.parametrize("name", NAMES)
def test_a_failed_candidate_check_produces_no_success_answer(tmp_path, name):
    # covers: ACS-1800b-2
    # angle: criterion
    """AC-2: stdout holds exactly one JSON document and it is not landed / already_set."""
    one_record(tmp_path, "GE-123a-4", name)
    proc = run_seamed(tmp_path, [CUT_OFF], *NOTES)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1, proc.stdout
    assert json.loads(lines[0])["outcome"] == "refused_candidate_check", lines[0]


@pytest.mark.parametrize("name", NAMES)
def test_candidate_that_alters_title_is_refused_naming_the_other_field(tmp_path, name):
    # covers: ACS-1800b-2
    # angle: discrimination
    """AC-2: a notes request whose candidate also changes title is refused, differing_fields lists title.

    Wrong versions caught: drop the every-other-field-loads-equal condition; check only that
    the candidate parses.
    """
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    answer = answer_of(run_seamed(tmp_path, [RETITLE], *NOTES))
    assert answer["outcome"] == "refused_candidate_check", answer
    assert "notes" in answer["reason"], answer
    assert answer["differing_fields"] == ["title"], answer
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", NAMES)
def test_disallowed_work_status_value_is_refused_naming_the_allowed_values(tmp_path, name):
    # covers: ACS-1800b-2
    # angle: criterion
    """AC-2: work_status finished -> refused_value_not_allowed, allowed_values is the schema enum, bytes unchanged."""
    path, raw = one_record(tmp_path, "GE-123a-4", name)
    schema = json.loads((REPO_ROOT / "config" / "ac_store_schema.json").read_text(encoding="utf-8"))
    prop = schema["properties"]["work_status"]
    # The schema holds the enum directly or inside a oneOf branch (string | null).
    enum = prop["enum"] if "enum" in prop else next(b["enum"] for b in prop["oneOf"] if "enum" in b)
    assert enum and "finished" not in enum
    proc = run_cli(tmp_path, *set_args("GE-123a-4", "work_status", "finished"))
    answer = answer_of(proc)
    assert answer["outcome"] == "refused_value_not_allowed", answer
    assert "work_status" in answer["reason"], answer
    assert answer["allowed_values"] == enum, answer
    assert proc.returncode != 0
    assert path.read_bytes() == raw


def test_ki_acs_017_regression_file_runs_against_the_writer_for_the_candidate_check(tmp_path):
    # covers: ACS-1800b-2
    # angle: criterion
    """AC-2: the KI-ACS-017 adapted copy passes in full AND the writer it calls runs through _ac_record_guard."""
    assert_parity("test_acd_1200b_5_ii", tmp_path)
    probe = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); import ac_record; "
         "sys.exit(0 if '_ac_record_guard' in sys.modules and hasattr(sys.modules['_ac_record_guard'], 'CANDIDATE_HOOK') else 3)",
         str(SCRIPTS_AC_STORE)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert probe.returncode == 0, "the writer does not load _ac_record_guard (candidate check seam missing): " + probe.stderr[-300:]
