"""
MODULE: unit_tests/ac_store/test_tq_100b_4_i_malformed_tags.py
GOAL: RED stubs for TQ-100b-4-i -- a genuine tag whose value is not id-shaped is
    reported as a malformed tag (a class distinct from a dangling reference), so
    the TQ-100b-4 narrowing does not become a false negative.
Verdict contract: see _tq_100b_4_verdict_support.py.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq_100b_4_verdict_support as vs  # noqa: E402


def _planted(value: str, name: str = "test_planted") -> str:
    return f"{vs.MARK}{value}\ndef {name}():\n    assert True\n"


class TestMalformedTags(unittest.TestCase):
    def test_malformed_tag_in_tag_position_is_reported_as_malformed(self):
        # covers: TQ-100b-4-i
        # angle: criterion
        """A typo'd id (underscore for hyphen) above a real test is reported as
        malformed, naming file, function and the captured value verbatim."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = vs.write_tree(Path(tmp), {"test_planted.py": _planted("TQ-100b_4")})
            verdict = vs.run_verdict(tree)
        records = verdict["malformed_tags"]
        self.assertEqual(1, len(records), records)
        rec = records[0]
        self.assertEqual("TQ-100b_4", rec["value"])
        self.assertEqual("test_planted", rec["function"])
        self.assertEqual("test_planted.py", Path(str(rec["file"])).name)
        self.assertNotIn("TQ-100b_4", vs.dangling_ids(verdict))

    def test_malformed_tag_is_a_distinct_report_class_from_dangling_reference(self):
        # covers: TQ-100b-4-i
        # angle: boundary
        """One run, one tree: a shape-invalid tag and a well-shaped unresolvable
        tag land in separate classes, neither in the other's list."""
        files = {
            "test_bad_shape.py": _planted("TODO", "test_bad_shape"),
            "test_good_shape.py": _planted("ACS-999z-9", "test_good_shape"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            verdict = vs.run_verdict(vs.write_tree(Path(tmp), files))
        self.assertEqual(["TODO"], vs.malformed_values(verdict))
        self.assertEqual(["ACS-999z-9"], vs.dangling_ids(verdict))

    def test_malformed_tag_survives_to_the_done_proof_entry_point(self):
        # covers: TQ-100b-4-i
        # angle: reachability
        """The done-proof entry point, run as a subprocess over the planted tree,
        emits the malformed record with its file:line location, and the verdict
        stays ineligible (the report is consumed, not merely computed)."""
        body = "import os\n\n" + _planted("TQ_100b-4")
        with tempfile.TemporaryDirectory() as tmp:
            tree = vs.write_tree(Path(tmp), {"test_planted.py": body})
            verdict = vs.run_verdict(tree)
        records = verdict["malformed_tags"]
        self.assertEqual(["TQ_100b-4"], [r["value"] for r in records])
        self.assertTrue(str(records[0]["location"]).endswith("test_planted.py:3"), records[0])
        self.assertFalse(verdict["eligible"])

    def test_removing_the_planted_tag_line_removes_the_report_and_nothing_else(self):
        # covers: TQ-100b-4-i
        # angle: failure
        # must_catch: reader silently drops shape-invalid tags, or reports from a fixed value list
        """Negative control through the same entry point: with only the planted tag
        line deleted the malformed list is empty and every other part of the
        verdict is identical to the first run."""
        other = _planted("QQ-805", "test_other")
        with tempfile.TemporaryDirectory() as tmp:
            tree = vs.write_tree(Path(tmp), {
                "test_other.py": other,
                "test_planted.py": _planted("TQ_100b-4"),
            })
            first = vs.run_verdict(tree)
            (tree / "test_planted.py").write_text("def test_planted():\n    assert True\n", encoding="utf-8")
            second = vs.run_verdict(tree)
        self.assertEqual(["TQ_100b-4"], vs.malformed_values(first))
        self.assertEqual([], second["malformed_tags"])
        self.assertEqual(["QQ-805"], vs.dangling_ids(second))
        strip = lambda v: {k: val for k, val in v.items() if k != "malformed_tags"}  # noqa: E731
        self.assertEqual(strip(first), strip(second))


    def test_typo_after_a_valid_id_and_an_empty_capture_are_reported(self):
        # covers: TQ-100b-4-i
        # angle: boundary
        # must_catch: a typo after a valid id on a comma line, or a bare marker, is silently dropped
        """A comma line whose second value is a typo still reports the typo (the
        valid first id stays a tag), and a bare marker with no value is reported."""
        files = {
            "test_comma.py": _planted("QQ-806, TQ-100b_4", "test_comma"),
            "test_bare.py": f"{vs.MARK.rstrip()}\ndef test_bare():\n    assert True\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            verdict = vs.run_verdict(vs.write_tree(Path(tmp), files))
        self.assertEqual(["<empty>", "TQ-100b_4"], sorted(vs.malformed_values(verdict)))
        self.assertEqual(["QQ-806"], vs.dangling_ids(verdict))

    def test_unreadable_test_file_is_reported_unscannable(self):
        # covers: TQ-100b-4-ii
        # angle: failure
        """A test file that is not valid UTF-8 is listed as unscannable, not read
        as a file with zero tags."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = vs.write_tree(Path(tmp), {"test_ok.py": _planted("QQ-807", "test_ok")})
            (tree / "test_latin1.py").write_bytes(b"# caf\xe9\ndef test_x():\n    assert True\n")
            verdict = vs.run_verdict(tree)
        self.assertEqual(["test_latin1.py"], [Path(f).name for f in verdict["unscannable_files"]])
        self.assertEqual(["QQ-807"], vs.dangling_ids(verdict))


if __name__ == "__main__":
    unittest.main()
