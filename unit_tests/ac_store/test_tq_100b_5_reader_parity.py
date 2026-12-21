"""
MODULE: unit_tests/ac_store/test_tq_100b_5_reader_parity.py
GOAL: RED stubs for TQ-100b-5 (ac_store half): the closed set of four coverage-tag
    recognition rules (R1, R1f, R2, R3) must agree over real files. The parity
    CLI contract is documented in _tq_100b_support.py. All runs use the DEPLOYED
    copy of the parity check (real build.py deploy) over real on-disk trees.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq_100b_support as sup  # noqa: E402

_RULES = ["R1", "R1f", "R2", "R3"]


def _spelling_tree(root: Path) -> Path:
    """A tree exercising the spellings the four rules historically disagree on."""
    tree = root / "vocab_tests"
    tree.mkdir()
    lines = [
        "def test_hash():\n    " + "# cov" + "ers: QQ-771\n    assert True\n",
        "def test_slashes():\n    " + "// cov" + "ers: QQ-772\n    assert True\n",
        "def test_comma():\n    " + "# cov" + "ers: QQ-773,\n    assert True\n",
        "def test_placeholder():\n    " + "# cov" + "ers: <id>\n    assert True\n",
        "def test_short_number():\n    " + "# cov" + "ers: QQ-7\n    assert True\n",
    ]
    (tree / "test_vocab.py").write_text("\n".join(lines), encoding="utf-8")
    return tree


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class TestReaderParity(unittest.TestCase):
    def _guardian(self) -> Path:
        return sup.deployed_scripts_dir() / "commit_guardian"

    def test_both_readers_produce_the_same_record_set_over_the_committed_tree(self):
        # covers: TQ-100b-5
        # angle: criterion
        """Every rule's records over the committed unit_tests tree are identical
        (file, function, value, verdict): no disagreement, real records seen."""
        rc, payload, out, err = sup.run_parity(self._guardian(), sup.UNIT_TESTS)
        self.assertIsNotNone(payload, f"no JSON verdict: {out!r} {err[-800:]!r}")
        self.assertEqual([], payload["disagreements"])
        self.assertGreater(payload["records"], 1000)
        self.assertEqual((0, True), (rc, payload["ok"]))

    def test_shared_tag_vocabulary_is_single_sourced_across_the_two_consumers(self):
        # covers: TQ-100b-5
        # angle: seam
        """Real done-proof reader output and real commit-guardian reader output are
        piped into the comparison over a tree of every contested spelling (a double
        slash tag, trailing comma, placeholder, short number): the recognition
        vocabularies must not be maintained independently, so none disagree."""
        with tempfile.TemporaryDirectory() as tmp:
            tree = _spelling_tree(Path(tmp))
            rc, payload, out, err = sup.run_parity(self._guardian(), tree)
        self.assertIsNotNone(payload, f"no JSON verdict: {out!r} {err[-800:]!r}")
        self.assertEqual([], payload["disagreements"])
        self.assertEqual(0, rc)
        self.assertEqual(5, payload["records"], "exactly the five contested captures are compared")

    def test_every_named_recognition_rule_is_included_in_the_comparison(self):
        # covers: TQ-100b-5
        # angle: criterion
        """The comparison covers all four named rules: a change to ANY single rule
        must be seen by it, so dropping a rule from the comparison turns this red."""
        problems: list[str] = []
        for rule in _RULES:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                guardian = sup.copy_deployed_project(tmp_path, with_source=False)
                tree = sup.make_probe_tree(tmp_path)
                rc0, p0, _, e0 = sup.run_parity(guardian, tree)
                if p0 is None or p0.get("rules") != _RULES or rc0 != 0:
                    problems.append(f"{rule}: baseline run wrong rc={rc0} rules={(p0 or {}).get('rules')} {e0[-200:]!r}")
                    continue
                sup.apply_change(guardian.parent, rule)
                rc, payload, out, err = sup.run_parity(guardian, tree)
                found = (payload or {}).get("disagreements", [])
                expected_accepted = sorted(set(_RULES) - {rule})
                ok = (
                    rc != 0
                    and len(found) == 1
                    and found[0]["value"] == "QQ-777"
                    and found[0]["rejected_by"] == [rule]
                    and sorted(found[0]["accepted_by"]) == expected_accepted
                )
                if not ok:
                    problems.append(f"{rule}: change not seen as the single rejecting rule (rc={rc}, found={found})")
        self.assertEqual([], problems)


if __name__ == "__main__":
    unittest.main()
