"""
MODULE: unit_tests/commit_guardian/test_tq_100b_5_parity_entry_point.py
GOAL: RED stubs for TQ-100b-5 (commit_guardian half): the parity verdict must be
    reached AND acted on by its production entry point (the deployed
    check_coverage_tag_parity.py CLI), and the DEPLOYED copies must agree after a
    real build.py deploy. Contract: unit_tests/ac_store/_tq_100b_support.py.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ac_store"))
import _tq_100b_support as sup  # noqa: E402


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class TestParityEntryPoint(unittest.TestCase):
    def test_parity_verdict_is_reached_and_consumed_by_its_production_entry_point(self):
        # covers: TQ-100b-5
        # angle: reachability
        """Subprocess the real runner twice over the same on-disk tree: agreeing
        readers exit 0, a one-sided change exits non-zero with the verdict in the
        payload. Exit status must follow the comparison (control + negative)."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            guardian = sup.copy_deployed_project(tmp_path, with_source=False)
            tree = sup.make_probe_tree(tmp_path)
            rc_ok, ok, out, err = sup.run_parity(guardian, tree)
            self.assertIsNotNone(ok, f"runner printed no verdict: {out!r} {err[-800:]!r}")
            self.assertEqual((0, True, []), (rc_ok, ok["ok"], ok["disagreements"]))
            self.assertEqual(["R1", "R1f", "R2", "R3"], ok["rules"])
            sup.apply_change(guardian.parent, "R3")
            rc_bad, bad, _, err_bad = sup.run_parity(guardian, tree)
            self.assertEqual(1, rc_bad)
            self.assertFalse(bad["ok"])
            self.assertEqual("QQ-777", bad["disagreements"][0]["value"])
            self.assertIn("QQ-777", err_bad)

    def test_parity_holds_between_the_deployed_copies_after_build(self):
        # covers: TQ-100b-5
        # angle: deployed
        """The DEPLOYED readers (real build.py deploy) agree over the committed tree,
        and the deployed check_test_ac_tags agrees with its template SOURCE
        (rule R2src), so a change landed only in scripts/ cannot hide."""
        guardian = sup.deployed_scripts_dir() / "commit_guardian"
        rc, payload, out, err = sup.run_parity(
            guardian, sup.UNIT_TESTS, source_dir=sup.SOURCE_GUARDIAN_TEMPLATES
        )
        self.assertIsNotNone(payload, f"no JSON verdict: {out!r} {err[-800:]!r}")
        self.assertIn("R2src", payload["rules"])
        self.assertEqual([], payload["disagreements"])
        self.assertEqual(0, rc)


if __name__ == "__main__":
    unittest.main()
