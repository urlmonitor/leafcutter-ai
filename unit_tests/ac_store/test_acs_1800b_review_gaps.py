"""
MODULE: unit_tests/ac_store/test_acs_1800b_review_gaps.py
GOAL: Red tests for three gaps an independent review found in the ACS-1800b build:
    (1) the per-record lock must not depend on TMPDIR/TEMP/TMP (ACS-1800b-3, IT PO
    DECISION 1 and the 2026-12-22 amendment), (2) already_set is decided by loaded-value
    equality, so True / 1.0 are not already in [1] (ACS-1800b-4), (3) a non-finite or
    negative wait limit through the Python API is refused at once, never waited on.

Fixtures are frozen real records (ACS-200e), LF and CRLF.  The home / cache base is
isolated per test so nothing touches the real ~/.cache.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import (  # noqa: E402
    NAMES, final_loads, seam_cmd, set_args, wait_for_marker,
)
from _ac_record_support import AC_RECORD_CLI, SCRIPTS_AC_STORE, answer_of, frozen, one_record  # noqa: E402

sys.path.insert(0, str(SCRIPTS_AC_STORE))


def _isolated_env(tmp_path: Path, tmpdir: Path) -> dict[str, str]:
    """Environment with TMPDIR/TEMP/TMP at *tmpdir* and every per-user cache base inside tmp_path."""
    home = tmp_path / "home"
    (home / ".cache").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(tmpdir), "TEMP": str(tmpdir), "TMP": str(tmpdir),
        "HOME": str(home), "XDG_CACHE_HOME": str(home / ".cache"),
        "LOCALAPPDATA": str(home / "AppData"), "USERPROFILE": str(home),
    })
    return env


def _tmpdir(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.mkdir()
    return path


@pytest.mark.parametrize("stage", ["after_read", "before_swap"])
@pytest.mark.parametrize("name", NAMES)
def test_writers_with_different_tmpdir_values_still_exclude_each_other(tmp_path, name, stage):
    # covers: ACS-1800b-3
    # angle: discrimination
    """AC-3: A (TMPDIR=d1) is blocked holding the record; B (TMPDIR=d2, short wait limit) must be
    busy, and no answer reports a change the other erased.

    Wrong versions caught: lock file under the system temporary directory (TMPDIR changes which
    file is locked, so B lands while A is paused); lock keyed by TMPDIR.
    """
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    d1, d2 = _tmpdir(tmp_path, "tmp_a"), _tmpdir(tmp_path, "tmp_b")
    marker, release = tmp_path / "paused.marker", tmp_path / "release.flag"
    hook = {"seam": "stage_hook", "kind": "block", "stage": stage, "marker": str(marker), "release": str(release)}
    a_proc = subprocess.Popen(
        seam_cmd([hook], *set_args("ACS-200e", "work_status", "in_progress")), cwd=str(tmp_path),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_isolated_env(tmp_path, d1))
    wait_for_marker(a_proc, marker)
    try:
        b_proc = subprocess.run(
            [sys.executable, str(AC_RECORD_CLI), *set_args("ACS-200e", "readiness", "reviewed", "--wait-limit", "1")],
            cwd=str(tmp_path), capture_output=True, text=True, timeout=60, check=False,
            env=_isolated_env(tmp_path, d2))
    finally:
        release.write_text("go", encoding="utf-8")
    out, _err = a_proc.communicate(timeout=60)
    a_answer, b_answer = json.loads(out.strip().splitlines()[-1]), answer_of(b_proc)
    assert b_answer["outcome"] == "refused_busy", (b_answer, a_answer)
    assert a_answer["outcome"] == "landed", a_answer
    final = final_loads(path)
    assert final["work_status"] == "in_progress"
    assert final["readiness"] != "reviewed"


@pytest.mark.parametrize("name", NAMES)
def test_no_lock_file_is_created_under_tmpdir(tmp_path, name):
    # covers: ACS-1800b-3
    # angle: criterion
    """AC-3: with TMPDIR/TEMP/TMP set to an empty directory, a change that lands leaves it empty."""
    one_record(tmp_path, "ACS-200e", name)
    tmpdir = _tmpdir(tmp_path, "tmp_only")
    proc = subprocess.run(
        [sys.executable, str(AC_RECORD_CLI), *set_args("ACS-200e", "work_status", "in_progress")],
        cwd=str(tmp_path), capture_output=True, text=True, timeout=60, check=False,
        env=_isolated_env(tmp_path, tmpdir))
    assert answer_of(proc)["outcome"] == "landed", proc.stdout
    assert sorted(os.listdir(tmpdir)) == [], "a lock file (or other debris) was created under TMPDIR"


def _record_with_integer_list() -> bytes:
    """Frozen real ACS-200e whose implemented_by list holds the integer 1 (list lines replaced, rest verbatim)."""
    data = frozen("ACS-200e")
    old = (b"implemented_by:\n- scripts/ac_store/validate_ac_schema.py\n"
           b"- unit_tests/ac_store/test_acs_200e_validator_schema_parity.py\n")
    assert old in data, "the frozen record's implemented_by block changed"
    return data.replace(old, b"implemented_by:\n- 1\n")


@pytest.mark.parametrize("item", [True, 1.0])
@pytest.mark.parametrize("name", NAMES)
def test_add_item_of_a_value_loading_unequal_to_an_existing_item_lands(tmp_path, monkeypatch, name, item):
    # covers: ACS-1800b-4
    # angle: discrimination
    """AC-4: already_set is loaded-value equality: True and 1.0 are not the value 1 the list holds.

    Wrong versions caught: Python `item in current` (True == 1 and 1.0 == 1 answer already_set);
    comparing with ==. Control: the integer 1 itself is already_set.
    """
    import ac_record  # noqa: PLC0415

    path, raw = one_record(tmp_path, "ACS-200e", name, data=_record_with_integer_list())
    monkeypatch.chdir(tmp_path)
    control = ac_record.add_item("ACS-200e", "implemented_by", 1)
    assert control["outcome"] == "already_set", control
    assert path.read_bytes() == raw
    answer = ac_record.add_item("ACS-200e", "implemented_by", item)
    assert answer["outcome"] == "landed", answer
    items = final_loads(path)["implemented_by"]
    assert [type(x) for x in items] == [int, type(item)], items
    assert items[1] == item


_NON_FINITE = ["float('nan')", "float('inf')", "-1.0", "float('-inf')"]


def _api_call_script(expr: str) -> str:
    return (
        "import json, sys\n"
        f"sys.path.insert(0, {str(SCRIPTS_AC_STORE)!r})\n"
        "import ac_record\n"
        f"print(json.dumps(ac_record.set_field('ACS-200e', 'work_status', 'in_progress', wait_limit_seconds={expr})))\n"
    )


@pytest.mark.parametrize("expr", _NON_FINITE)
def test_api_refuses_a_non_finite_or_negative_wait_limit_at_once(tmp_path, expr):
    # covers: ACS-1800b-3
    # angle: failure
    """AC-3: wait_limit_seconds nan / inf / negative through the Python API is refused, like the CLI.

    Run in a subprocess with a timeout so a regression cannot hang the suite.  Wrong version
    caught: passing the value straight to the lock wait (nan never expires; inf waits forever).
    """
    path, raw = one_record(tmp_path, "ACS-200e", "lf")
    tmpdir = _tmpdir(tmp_path, "tmp_api")
    try:
        proc = subprocess.run([sys.executable, "-c", _api_call_script(expr)], cwd=str(tmp_path),
                              capture_output=True, text=True, timeout=20, check=False,
                              env=_isolated_env(tmp_path, tmpdir))
    except subprocess.TimeoutExpired:
        pytest.fail(f"set_field(wait_limit_seconds={expr}) did not return within 20 s")
    answer = json.loads(proc.stdout.strip().splitlines()[-1])
    assert answer["outcome"] == "refused_input_not_accepted", answer
    assert "wait" in answer["reason"].lower(), answer
    assert path.read_bytes() == raw


@pytest.mark.parametrize("expr", ["float('nan')", "float('inf')"])
def test_api_wait_limit_does_not_wait_forever_while_the_record_is_held(tmp_path, expr):
    # covers: ACS-1800b-3
    # angle: failure
    """AC-3: with the record held by a paused writer, a nan / inf wait limit is still refused at once."""
    one_record(tmp_path, "ACS-200e", "lf")
    d1 = _tmpdir(tmp_path, "tmp_a")
    marker, release = tmp_path / "paused.marker", tmp_path / "release.flag"
    hook = {"seam": "stage_hook", "kind": "block", "stage": "after_read", "marker": str(marker), "release": str(release)}
    holder = subprocess.Popen(
        seam_cmd([hook], *set_args("ACS-200e", "work_status", "in_progress")), cwd=str(tmp_path),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=_isolated_env(tmp_path, d1))
    wait_for_marker(holder, marker)
    try:
        script = _api_call_script(expr).replace("'work_status', 'in_progress'", "'readiness', 'reviewed'")
        try:
            proc = subprocess.run([sys.executable, "-c", script], cwd=str(tmp_path), capture_output=True,
                                  text=True, timeout=15, check=False, env=_isolated_env(tmp_path, d1))
        except subprocess.TimeoutExpired:
            pytest.fail(f"set_field(wait_limit_seconds={expr}) waited while the record was held")
    finally:
        release.write_text("go", encoding="utf-8")
        holder.communicate(timeout=60)
    answer = json.loads(proc.stdout.strip().splitlines()[-1])
    assert answer["outcome"] == "refused_input_not_accepted", answer
