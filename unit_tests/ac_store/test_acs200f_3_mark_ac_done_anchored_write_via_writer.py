"""
MODULE: unit_tests/ac_store/test_acs200f_3_mark_ac_done_anchored_write_via_writer.py
GOAL: test_acs200f_3_mark_ac_done_anchored_write.py (KI-ACS-20260925) pointed at the
    AC-record writer, as ACS-1800a-2's notes define it: the subject call
    (the mark_ac_done.py command) is replaced by ``ac_record.set_field``; no assertion
    is deleted, loosened or skipped.

Allowed adaptations used here (ACS-1800a-2 notes): (3) the old tool's exit status is
read from the writer's answer (``outcome == "landed"``). The records are the
original's own bytes, placed in a store under ``docs/acceptance-criteria`` with the
working directory inside it, which is how the writer finds a record (by its id).
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling _via_writer_done_proof helper

import ac_record  # noqa: E402
from _via_writer_done_proof import make_proof_tree  # noqa: E402

_AC_ID = "ZZ-100a-1"

# The prose line quoting the literal sits ABOVE the real key, which is exactly
# the shape that made the unanchored replace edit the wrong occurrence.
_RECORD_LINES = [
    f"id: {_AC_ID}",
    "title: \"Synthetic AC whose prose quotes the key\"",
    "component: ac-store",
    "level: L2",
    "status: active",
    "notes: |",
    "  Reset to work_status: todo after the revert of the earlier fix.",
    "criteria: |",
    "  Given a record",
    "  When it is marked",
    "  Then it is done",
    "work_status: todo",
    "readiness: approved",
]
_KEY_INDEX = _RECORD_LINES.index("work_status: todo")


def _store_dir(root: Path) -> Path:
    """Return (creating it) the store directory under *root*."""
    subdir = root / "docs" / "acceptance-criteria" / "ac-store"
    subdir.mkdir(parents=True, exist_ok=True)
    return subdir


def _write_record(root: Path, newline: str) -> Path:
    """Write the synthetic record to disk with an explicit line ending."""
    path = _store_dir(root) / f"{_AC_ID}.yaml"
    make_proof_tree(root, [_AC_ID])  # ACS-1800e: done needs a passing tagged test in a git work tree
    path.write_bytes(newline.join(_RECORD_LINES).encode("utf-8") + newline.encode("utf-8"))
    return path


def _differing_line_indices(before: bytes, after: bytes) -> list[int]:
    """Return the indices of lines that differ byte-wise (line endings included)."""
    old = before.splitlines(keepends=True)
    new = after.splitlines(keepends=True)
    width = max(len(old), len(new))
    return [
        i for i in range(width)
        if i >= len(old) or i >= len(new) or old[i] != new[i]
    ]


def test_prose_literal_above_key_is_untouched_and_key_flips(tmp_path: Path, monkeypatch) -> None:
    """The real key flips to done; the prose quoting 'work_status: todo' does not change."""
    # covers: ACS-200f-3
    # angle: criterion
    path = _write_record(tmp_path, "\n")
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)

    answer = ac_record.set_field(_AC_ID, "work_status", "done")

    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    data = yaml.safe_load(after.decode("utf-8"))
    assert data["work_status"] == "done"
    assert "Reset to work_status: todo after the revert" in data["notes"]
    assert _differing_line_indices(before, after) == [_KEY_INDEX]


def test_crlf_record_stays_crlf_and_only_one_line_changes(tmp_path: Path, monkeypatch) -> None:
    """A CRLF record keeps CRLF on every line; only the work_status line differs."""
    # covers: ACS-200f-3
    # angle: criterion
    path = _write_record(tmp_path, "\r\n")
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)

    answer = ac_record.set_field(_AC_ID, "work_status", "done")

    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    lines = after.splitlines(keepends=True)
    assert all(line.endswith(b"\r\n") for line in lines)
    assert b"\r\r\n" not in after
    assert _differing_line_indices(before, after) == [_KEY_INDEX]
    assert lines[_KEY_INDEX] == b"work_status: done\r\n"
    assert yaml.safe_load(after.decode("utf-8"))["work_status"] == "done"


def test_lf_record_stays_lf_and_only_one_line_changes(tmp_path: Path, monkeypatch) -> None:
    """An LF record gains no CR bytes; only the work_status line differs."""
    # covers: ACS-200f-3
    # angle: criterion
    path = _write_record(tmp_path, "\n")
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)

    answer = ac_record.set_field(_AC_ID, "work_status", "done")

    assert answer["outcome"] == "landed", answer
    after = path.read_bytes()
    assert b"\r" not in after
    assert _differing_line_indices(before, after) == [_KEY_INDEX]
    assert after.splitlines(keepends=True)[_KEY_INDEX] == b"work_status: done\n"


# ---------------------------------------------------------------------------
# BO-202: the in_progress write for a composite uses the same anchored write.
# ---------------------------------------------------------------------------

_PARENT_ID = "ZZ-300a"
_CHILD_IDS = ["ZZ-300a-1", "ZZ-300a-2"]
_COMPOSITE_LINES = [
    f"id: {_PARENT_ID}",
    "title: \"Composite whose prose quotes the key\"",
    "component: ac-store",
    "level: L2",
    "status: active",
    "notes: |",
    "  Reset to work_status: todo after the revert of the earlier fix.",
    "criteria: |",
    "  Given children",
    "  When marked",
    "  Then in progress",
    "covered_by:",
    f"  - {_CHILD_IDS[0]}",
    f"  - {_CHILD_IDS[1]}",
    "work_status: todo",
    "readiness: approved",
]


def test_in_progress_write_is_anchored_and_preserves_line_endings(tmp_path: Path, monkeypatch) -> None:
    """A todo composite goes in_progress: only the key line changes, prose and LF endings intact."""
    # covers: BO-202
    # covers: ACS-200f-3
    # angle: real_artifact
    store = _store_dir(tmp_path)
    path = store / f"{_PARENT_ID}.yaml"
    path.write_bytes(("\n".join(_COMPOSITE_LINES) + "\n").encode("utf-8"))
    for child in _CHILD_IDS:
        data = {"id": child, "status": "active", "work_status": "todo", "covered_by": []}
        (store / f"{child}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)

    answer = ac_record.set_field(_PARENT_ID, "work_status", "in_progress")

    after = path.read_bytes()
    assert answer["outcome"] == "landed", answer
    data = yaml.safe_load(after.decode("utf-8"))
    assert data["work_status"] == "in_progress", answer
    assert "Reset to work_status: todo after the revert" in data["notes"]
    assert b"\r" not in after
    key_index = _COMPOSITE_LINES.index("work_status: todo")
    assert _differing_line_indices(before, after) == [key_index]
    assert after.splitlines(keepends=True)[key_index] == b"work_status: in_progress\n"
