"""
MODULE: unit_tests/ac_store/test_bo2400e_4_crlf_preservation_via_writer.py
GOAL: unit_tests/build_orchestration/test_bo2400e_4_crlf_preservation.py (KI-BO-022 /
    BO-2400e-4) pointed at the AC-record writer, as ACS-1800a-2's notes define it:
    both subject calls (``claim_build_set`` and ``_update_ac_work_status``) become
    ``ac_record.set_field(id, "work_status", value)``; every test and assertion of the
    original is kept (same classes, same test names, same 3 tests).

Allowed adaptations used here (ACS-1800a-2 notes):
  (3) ``result["success"]`` / ``result["claimed"]`` of claim_build_set are read from
      the writer's answer (``outcome == "landed"``, ``id`` equal to the claimed id).
Every post-condition is read as bytes, as in the original. The fixture is the
original's own: the real BO-2400a-3-i record with LF converted to CRLF, written into
a temporary store the writer can find by id (working directory moved into it).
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

_AC_STORE_DIR = (
    _REPO_ROOT / "docs" / "acceptance-criteria" / "build-orchestration" / "BO-2400-fast-lane-build"
)
_AC_FIXTURE_SOURCE = _AC_STORE_DIR / "BO-2400a-3-i.yaml"
_AC_ID = "BO-2400a-3-i"


def _make_crlf_fixture(
    target_dir: Path, filename: str, *, work_status_before: str = "todo"
) -> bytes:
    """Write a CRLF-converted copy of the real BO-2400a-3-i.yaml fixture into
    *target_dir* and return the bytes written.
    """
    text = _AC_FIXTURE_SOURCE.read_bytes().decode("utf-8")
    assert "\r\n" not in text, (
        "Source fixture already contains CRLF line endings -- the "
        "byte-count assumptions in this test file no longer hold; pick "
        "a different LF-only real store fixture."
    )
    text = text.replace("work_status: done", f"work_status: {work_status_before}", 1)
    crlf_bytes = text.replace("\n", "\r\n").encode("utf-8")
    (target_dir / filename).write_bytes(crlf_bytes)
    return crlf_bytes


def _parse_ignoring_crlf(raw_bytes: bytes) -> dict:
    """Parse YAML from *raw_bytes*, normalising CRLF to LF first."""
    return yaml.safe_load(raw_bytes.decode("utf-8").replace("\r\n", "\n"))


class _StoreCase(unittest.TestCase):
    """Base: a temporary store holding the CRLF fixture, working directory inside it."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.tmp_path = self.root / "docs" / "acceptance-criteria" / "build-orchestration"
        self.tmp_path.mkdir(parents=True)
        # ACS-1800e: writing done needs a passing tagged test in a git work tree holding the store
        make_proof_tree(self.root, [_AC_ID])
        self.fixture_path = self.tmp_path / "BO-2400a-3-i.yaml"
        self.original_bytes = _make_crlf_fixture(self.tmp_path, "BO-2400a-3-i.yaml")
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)


class TestCrlfPreservedThroughClaimBuildSet(_StoreCase):
    """BO-2400e-4 / KI-BO-022: the claim flip (todo -> in_progress) goes through the writer."""

    def test_ac1_crlf_line_endings_survive_the_real_claim_flip(self) -> None:
        # covers: BO-2400e-4
        # angle: criterion
        """The record's CRLF line endings are present in the SAME COUNT after the claim flip (read as bytes)."""
        before_crlf_count = self.original_bytes.count(b"\r\n")
        self.assertGreater(
            before_crlf_count,
            0,
            "Fixture setup sanity check: the CRLF-converted fixture must "
            "actually contain CRLF sequences to test against.",
        )

        result = ac_record.set_field(_AC_ID, "work_status", "in_progress")

        self.assertEqual(
            result["outcome"],
            "landed",
            f"the writer must succeed against a well-formed store: {result}",
        )
        self.assertEqual(
            result["id"],
            _AC_ID,
            "the writer's answer must report the AC as the one changed.",
        )

        after_bytes = self.fixture_path.read_bytes()

        # Value-level check FIRST: this test cannot be satisfied by a no-op
        # that simply never writes the file -- work_status really must flip.
        after_value = _parse_ignoring_crlf(after_bytes)["work_status"]
        self.assertEqual(
            after_value,
            "in_progress",
            "the writer must actually flip work_status to in_progress on disk.",
        )

        after_crlf_count = after_bytes.count(b"\r\n")
        self.assertEqual(
            after_crlf_count,
            before_crlf_count,
            "Every CRLF line ending in the record must survive a "
            "work_status flip in the same count (BO-2400e-4 / KI-BO-022). "
            f"Before: {before_crlf_count} CRLF sequences; after: {after_crlf_count}.",
        )


class TestCrlfPreservedThroughDirectUpdateHelper(_StoreCase):
    """A tighter, diff-shaped pin on the writer's own change, reading bytes."""

    def test_ac1_every_line_including_the_changed_one_stays_crlf(self) -> None:
        # covers: BO-2400e-4
        # angle: criterion
        """After a work_status-only update EVERY line, the changed one included, still ends in CRLF."""
        answer = ac_record.set_field(_AC_ID, "work_status", "in_progress")
        self.assertEqual(answer["outcome"], "landed", answer)

        after_bytes = self.fixture_path.read_bytes()

        after_value = _parse_ignoring_crlf(after_bytes)["work_status"]
        self.assertEqual(
            after_value,
            "in_progress",
            "the writer must actually update work_status to the new value "
            "-- a no-op write is not an acceptable way to keep CRLF intact.",
        )

        bare_lf_count = after_bytes.count(b"\n") - after_bytes.count(b"\r\n")
        self.assertEqual(
            bare_lf_count,
            0,
            "Every line ending in the record must remain CRLF after a "
            "work_status-only update -- found "
            f"{bare_lf_count} bare-LF line ending(s) introduced by the update "
            "(BO-2400e-4 / KI-BO-022).",
        )

    def test_ac1_diff_against_original_shows_only_crlf_endings(self) -> None:
        # covers: BO-2400e-4
        # angle: criterion
        """The replacement work_status line is ALSO terminated by CRLF (same number of CRLF-delimited segments)."""
        before_lines = self.original_bytes.split(b"\r\n")

        answer = ac_record.set_field(_AC_ID, "work_status", "done")
        self.assertEqual(answer["outcome"], "landed", answer)

        after_bytes = self.fixture_path.read_bytes()
        after_segments = after_bytes.split(b"\r\n")
        self.assertEqual(
            len(after_segments),
            len(before_lines),
            "Splitting the updated file on CRLF must yield the same number "
            "of line-segments as the original -- if any line (including the "
            "changed work_status line) lost its CRLF terminator, this count "
            "drops sharply. "
            f"Before: {len(before_lines)} CRLF-delimited segments; "
            f"after: {len(after_segments)}.",
        )


if __name__ == "__main__":
    unittest.main()
