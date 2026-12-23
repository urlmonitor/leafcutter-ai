"""
MODULE: unit_tests/ac_store/test_bo2400e_3_i_unwritable_store_via_writer.py
GOAL: unit_tests/build_orchestration/test_bo2400e_3_i_unwritable_store.py (BO-2400e-3-i:
    a store that cannot be written is announced, and the build does not carry on as if
    it had been) pointed at the AC-record writer, as ACS-1800a-2's notes define it: the
    subject calls (the fast-lane ``claim`` command and ``claim_build_set``) become
    ``ac_record.set_field(id, "work_status", "in_progress")``; same classes, same test
    names, same 5 tests, no assertion deleted, loosened or skipped.

Allowed adaptations used here (ACS-1800a-2 notes):
  (3) the old command's printed JSON and exit status are read from the writer's
      answer: the announcement is the answer (it carries the record ``id`` and a
      ``reason`` naming the operating-system cause); "exit 0 / listed as claimed" is
      ``outcome`` in (landed, already_set); ``claim_result["success"]`` is the same test.
  (4) a permission-fault case that, run as root (where chmod does not fire), uses an
      injected fault instead: ``_ac_record_guard.create_temp_copy`` raises
      PermissionError(EACCES); the case is never skipped.
The fixture is the original's own: a byte copy of the real BO-2400e-3.yaml with its
work_status rewritten to todo, in a genuinely read-only directory (real chmod), placed
in a store the writer finds by id (working directory moved into it).
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))

import _ac_record_guard as guard  # noqa: E402
import ac_record  # noqa: E402

_AC_STORE_DIR = (
    _REPO_ROOT
    / "docs"
    / "acceptance-criteria"
    / "build-orchestration"
    / "BO-2400-fast-lane-build"
)
_AC_FIXTURE_SOURCE = _AC_STORE_DIR / "BO-2400e-3.yaml"
_AC_ID = "BO-2400e-3"
_SUCCESS = ("landed", "already_set")


def _claim() -> dict:
    """The adapted subject: the claim flip, through the writer."""
    return ac_record.set_field(_AC_ID, "work_status", "in_progress")


class _UnwritableStoreCase(unittest.TestCase):
    """Shared setup: a genuinely read-only temp AC store containing one real
    AC record whose progress write can never succeed.
    """

    _WORK_STATUS_LINE_RE = re.compile(r"^work_status:.*$", re.MULTILINE)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.ac_root = root / "docs" / "acceptance-criteria" / "build-orchestration"
        self.ac_root.mkdir(parents=True)
        previous = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, previous)
        self.record_path = self.ac_root / f"{_AC_ID}.yaml"
        real_text = _AC_FIXTURE_SOURCE.read_text(encoding="utf-8")
        match = self._WORK_STATUS_LINE_RE.search(real_text)
        self.assertIsNotNone(
            match,
            "Test setup sanity check: expected to find a column-0 "
            "'work_status:' line in the real BO-2400e-3.yaml fixture "
            "to rewrite to the todo precondition.",
        )
        assert match is not None
        todo_text = real_text[: match.start()] + "work_status: todo" + real_text[match.end() :]
        self.record_path.write_text(todo_text, encoding="utf-8")
        self.original_bytes = self.record_path.read_bytes()
        self.original_dir_listing = sorted(p.name for p in self.ac_root.iterdir())

        # Make the write genuinely impossible under ANY safe-write strategy:
        # file read-only blocks a truncating open; directory read-only blocks
        # creating or renaming any companion/temp file.
        os.chmod(self.record_path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        os.chmod(self.ac_root, stat.S_IRUSR | stat.S_IXUSR)
        if os.geteuid() == 0:
            # permitted adaptation (4): chmod does not fire for root, inject the permission fault
            patcher = mock.patch.object(
                guard, "create_temp_copy", side_effect=PermissionError(errno.EACCES, "Permission denied")
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self) -> None:
        os.chmod(self.ac_root, stat.S_IRWXU)
        if self.record_path.exists():
            os.chmod(self.record_path, stat.S_IRWXU)


class TestUnwritableStoreFailureIsAnnounced(_UnwritableStoreCase):
    def test_unwritable_store_failure_is_announced_with_requirement_and_reason(self) -> None:
        # covers: BO-2400e-3-i
        # angle: criterion
        """The answer must name the failing requirement AND the underlying
        reason the write could not be made -- not a generic failure line, and
        not silence.
        """
        answer = _claim()
        combined = json.dumps(answer)
        self.assertIn(
            _AC_ID,
            combined,
            "The failure announcement must name the requirement it was "
            f"recording (BO-2400e-3-i). Answer: {combined!r}",
        )
        reason_keywords = ("permission", "denied", "errno", "oserror", "read-only")
        self.assertTrue(
            any(keyword in combined.lower() for keyword in reason_keywords),
            "The failure announcement must carry the underlying reason the "
            "write could not be made (BO-2400e-3-i), not a generic message. "
            f"Answer: {combined!r}",
        )
        self.assertEqual(answer["outcome"], "failed_write", answer)


class TestNoRecordChangedWhenWriteCannotBeMade(_UnwritableStoreCase):
    def test_no_record_is_changed_when_the_write_cannot_be_made(self) -> None:
        # covers: BO-2400e-3-i
        # angle: criterion
        """Every record in the store must be byte-identical to its
        pre-attempt content after a failed claim attempt against an
        unwritable store.
        """
        answer = _claim()
        self.assertEqual(answer["outcome"], "failed_write", answer)

        os.chmod(self.record_path, stat.S_IRUSR)
        after = self.record_path.read_bytes()
        self.assertEqual(
            after,
            self.original_bytes,
            "No record may be changed when the write cannot be made at all "
            "(BO-2400e-3-i).",
        )


class TestNoLeftoverFragmentRemains(_UnwritableStoreCase):
    def test_no_leftover_fragment_remains_in_the_store(self) -> None:
        # covers: BO-2400e-3-i
        # angle: criterion
        """The set of files present in the store directory after a failed
        attempt must equal the set present before it -- no staged companion
        or temp file left behind.
        """
        answer = _claim()
        self.assertEqual(answer["outcome"], "failed_write", answer)

        after_listing = sorted(p.name for p in self.ac_root.iterdir())
        self.assertEqual(
            after_listing,
            self.original_dir_listing,
            "No leftover fragment may remain in the store directory after a "
            f"failed write attempt (BO-2400e-3-i). Before: "
            f"{self.original_dir_listing}, after: {after_listing}",
        )


class TestBuildDoesNotProceedAsThoughProgressRecorded(_UnwritableStoreCase):
    def test_build_does_not_proceed_as_though_progress_was_recorded(self) -> None:
        # covers: BO-2400e-3-i
        # angle: criterion
        """The run must NOT report success -- a success answer would tell the
        caller it is safe to proceed as though the AC had been claimed.
        """
        answer = _claim()

        self.assertNotIn(
            answer["outcome"],
            _SUCCESS,
            "The writer must not report success when the progress write could "
            "not be made at all (BO-2400e-3-i) -- a success tells the caller it "
            f"is safe to proceed as though the AC had been claimed. Answer: {answer!r}",
        )
        self.assertNotEqual(
            ac_record._exit_status(answer["outcome"]),
            0,
            f"the command exit status for this answer must be non-zero: {answer!r}",
        )
        self.assertNotIn(
            "landed",
            json.dumps(answer),
            f"The answer must not say the AC was changed when its write could not be made. Answer: {answer!r}",
        )

    def test_claim_build_set_reports_failure_directly(self) -> None:
        # covers: BO-2400e-3-i
        # angle: criterion
        """Called directly (not through the command line), the writer must
        answer a failed write and must not name the AC as changed.
        """
        result = _claim()
        self.assertEqual(
            result["outcome"],
            "failed_write",
            "the writer must report a failed write when the underlying "
            f"write cannot be made (BO-2400e-3-i). Got: {result!r}",
        )
        self.assertEqual(result["id"], _AC_ID, result)
        # ACS-1800c-2: every answer carries every key, so "no value after" is a null value_after.
        self.assertIsNone(
            result.get("value_after"),
            f"the writer must not report a value after the change when its write failed. Got: {result!r}",
        )


if __name__ == "__main__":
    unittest.main()
