"""
MODULE: unit_tests/ac_store/test_ki_bo_023_valueerror_escapes_call_sites_via_writer.py
GOAL: unit_tests/build_orchestration/test_ki_bo_023_valueerror_escapes_call_sites.py (KI-BO-023:
    a record with two column-0 work_status lines must not leak a ValueError to the caller) pointed
    at the AC-record writer, as ACS-1800a-2's notes define it: the subject calls (claim_build_set,
    release_claim, mark_done_built_acs) become ``ac_record.set_field(id, "work_status", status)`` per
    record; same classes, same test names, same 4 tests.

Allowed adaptations used here (ACS-1800a-2 notes):
  (3) the writer's answer is read where the old code caught the exception: a record that cannot be
      written is an answer whose outcome is not landed / already_set (the old ``success`` False,
      ``skipped_uncovered``), never a raised error.
  The ``@unittest.expectedFailure`` decorators of the original are removed - that is the defect being
  closed (KI-BO-023), not a weakening: no assertion is deleted, loosened or skipped.
The fixtures are the original's own: byte copies of real BO-2400 records, the middle one with its
work_status line duplicated in place, in a store the writer finds by id (working directory moved in).
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling _via_writer_done_proof helper

import ac_record  # noqa: E402
from _via_writer_done_proof import make_proof_tree  # noqa: E402

_AC_STORE_DIR = _REPO_ROOT / "docs" / "acceptance-criteria" / "build-orchestration" / "BO-2400-fast-lane-build"
_FIXTURE_FIRST = _AC_STORE_DIR / "BO-2400e-1.yaml"
_FIXTURE_BAD = _AC_STORE_DIR / "BO-2400c-1-i.yaml"
_FIXTURE_LAST = _AC_STORE_DIR / "BO-2400e-2.yaml"
_SUCCESS = ("landed", "already_set")


def _set_work_status_line(text: str, new_status: str) -> str:
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("work_status:"):
            lines[i] = f"work_status: {new_status}{chr(10) if line.endswith(chr(10)) else ''}"
            break
    return "".join(lines)


def _duplicate_work_status_line(text: str) -> str:
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("work_status:"):
            lines.insert(i + 1, line)
            break
    return "".join(lines)


def _claim_all(ids: list[str], status: str) -> dict:
    """The adapted subject: one writer call per record; the answers stand where the exception was caught."""
    answers = {ac_id: ac_record.set_field(ac_id, "work_status", status) for ac_id in ids}
    claimed = [ac_id for ac_id, answer in answers.items() if answer["outcome"] in _SUCCESS]
    return {"answers": answers, "claimed": claimed, "success": len(claimed) == len(ids)}


class _RealAcStoreMixin:
    def _build_temp_store(self, pre_status: str) -> tuple[Path, str, str, str]:
        # The mixin is combined with unittest.TestCase, which provides _tmp and addCleanup.
        tmp_path = Path(getattr(self, "_tmp").name)
        ac_root = tmp_path / "docs" / "acceptance-criteria" / "build-orchestration"
        ac_root.mkdir(parents=True)
        # ACS-1800e: writing done needs a passing tagged test in a git work tree holding the store
        make_proof_tree(tmp_path, [_FIXTURE_FIRST.stem, _FIXTURE_BAD.stem, _FIXTURE_LAST.stem])
        previous = os.getcwd()
        os.chdir(tmp_path)
        getattr(self, "addCleanup")(os.chdir, previous)
        text_first = _set_work_status_line(_FIXTURE_FIRST.read_text(encoding="utf-8"), pre_status)
        text_bad = _duplicate_work_status_line(
            _set_work_status_line(_FIXTURE_BAD.read_text(encoding="utf-8"), pre_status))
        text_last = _set_work_status_line(_FIXTURE_LAST.read_text(encoding="utf-8"), pre_status)
        bad_match_count = sum(1 for line in text_bad.splitlines() if line.startswith("work_status:"))
        assert bad_match_count == 2, f"expected two column-0 work_status lines, got {bad_match_count}"
        (ac_root / _FIXTURE_FIRST.name).write_text(text_first, encoding="utf-8")
        (ac_root / _FIXTURE_BAD.name).write_text(text_bad, encoding="utf-8")
        (ac_root / _FIXTURE_LAST.name).write_text(text_last, encoding="utf-8")
        return ac_root, "BO-2400e-1", "BO-2400c-1-i", "BO-2400e-2"

    _ID_TO_FILENAME = {
        "BO-2400e-1": _FIXTURE_FIRST.name,
        "BO-2400c-1-i": _FIXTURE_BAD.name,
        "BO-2400e-2": _FIXTURE_LAST.name,
    }

    def _read_work_status(self, ac_root: Path, ac_id: str) -> str | None:
        data = yaml.safe_load((ac_root / self._ID_TO_FILENAME[ac_id]).read_text(encoding="utf-8"))
        return data.get("work_status") if isinstance(data, dict) else None


class _Base(_RealAcStoreMixin, unittest.TestCase):
    pre_status = "todo"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.ac_root, self.id_first, self.id_bad, self.id_last = self._build_temp_store(pre_status=self.pre_status)


class TestClaimBuildSetDoesNotLeakValueError(_Base):
    """KI-BO-023 call site 1, through the writer."""

    def test_claim_build_set_does_not_leak_valueerror(self) -> None:
        # refs: KI-BO-023
        """The claim returns a payload - not an exception - and reports the batch as failed."""
        try:
            result = _claim_all([self.id_first, self.id_bad, self.id_last], "in_progress")
        except ValueError as exc:
            self.fail(f"the writer leaked ValueError instead of answering (KI-BO-023): {exc!r}")
        self.assertIsInstance(result, dict)
        self.assertIn("claimed", result)
        self.assertFalse(result.get("success", True))


class TestClaimedRecordsAreNotStrandedWhenClaimAborts(_Base):
    """KI-BO-023 consequence 1."""

    def test_records_already_flipped_are_not_stranded_when_claim_aborts(self) -> None:
        # refs: KI-BO-023
        """No AC is left in_progress on disk without being named in the returned claimed list."""
        exc_raised = None
        result = None
        try:
            result = _claim_all([self.id_first, self.id_bad, self.id_last], "in_progress")
        except ValueError as exc:
            exc_raised = exc
        in_progress_ids = [i for i in (self.id_first, self.id_bad, self.id_last)
                           if self._read_work_status(self.ac_root, i) == "in_progress"]
        if exc_raised is not None:
            self.fail(f"the writer raised and returned no payload, {in_progress_ids!r} stranded: {exc_raised!r}")
        assert result is not None
        stranded = [i for i in in_progress_ids if i not in result.get("claimed", [])]
        self.assertEqual(stranded, [])


class TestReleaseClaimCompletesDespiteOneBadRecord(_Base):
    """KI-BO-023 consequence 2."""

    pre_status = "in_progress"

    def test_release_claim_completes_every_record_despite_one_bad_record(self) -> None:
        # refs: KI-BO-023
        """Every other record is released even though one in the middle cannot be updated."""
        try:
            _claim_all([self.id_first, self.id_bad, self.id_last], "todo")
        except ValueError as exc:
            self.fail(f"the release aborted mid-loop on the bad record: {exc!r}")
        self.assertEqual(self._read_work_status(self.ac_root, self.id_first), "todo")
        self.assertEqual(self._read_work_status(self.ac_root, self.id_last), "todo")


class TestMarkDoneBuiltAcsDoesNotLeakValueError(_Base):
    """KI-BO-023 call site 3."""

    pre_status = "in_progress"

    def test_mark_done_built_acs_does_not_leak_valueerror(self) -> None:
        # refs: KI-BO-023
        """The bad record is reported as skipped (not landed); the others are marked done."""
        try:
            result = _claim_all([self.id_first, self.id_bad, self.id_last], "done")
        except ValueError as exc:
            self.fail(f"the writer leaked ValueError instead of answering (KI-BO-023): {exc!r}")
        self.assertIsInstance(result, dict)
        skipped_uncovered = [i for i, a in result["answers"].items() if a["outcome"] not in _SUCCESS]
        self.assertIn(self.id_bad, skipped_uncovered)
        self.assertEqual(self._read_work_status(self.ac_root, self.id_first), "done")
        self.assertEqual(self._read_work_status(self.ac_root, self.id_last), "done")


if __name__ == "__main__":
    unittest.main()
