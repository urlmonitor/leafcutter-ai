"""TQ-100e-1-iii: switching the mode changes behaviour with no test edit."""

from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100e_1_support as s


def _hashes(paths) -> dict[str, str]:
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


class TestModeSwitch(unittest.TestCase):
    def test_only_the_mode_value_changes_and_the_outcome_follows_it(self):
        # covers: TQ-100e-1-iii
        # angle: discrimination
        """report-only -> exit 0, blocking -> exit 1, no test file byte changed."""
        with sup.tempdir() as t:
            store, suite, paths = s.make_suite(Path(t), {"shipped": s.DONE_AC})
            before = _hashes(sorted(suite.glob("*.py")))
            first = s.run(paths, store, mode="report-only")
            second = s.run(paths, store, mode="blocking")
            after = _hashes(sorted(suite.glob("*.py")))
            self.assertEqual(before, after)
            self.assertEqual(first.returncode, 0, first.stdout)
            self.assertEqual(second.returncode, 1, second.stdout)
            self.assertEqual(sup.outcomes(second).get("test_shipped"), "FAILED", second.stdout)

    def test_every_order_of_the_three_modes_gives_each_mode_its_own_outcome(self):
        # covers: TQ-100e-1-iii
        # angle: criterion
        """Each mode yields the same outcome whatever ran before it; the modes differ."""
        with sup.tempdir() as t:
            store, suite, paths = s.make_suite(
                Path(t), {"shipped": s.DONE_AC, "inflight": s.TODO_AC}
            )
            before = _hashes(sorted(suite.glob("*.py")))
            orders = [list(s.MODES), list(reversed(s.MODES))]
            seen: dict[str, set[tuple]] = {m: set() for m in s.MODES}
            for order in orders:
                for mode in order:
                    res = s.run(paths, store, mode=mode)
                    out = sup.outcomes(res)
                    seen[mode].add((res.returncode, out.get("test_shipped"), out.get("test_inflight")))
            self.assertEqual(before, _hashes(sorted(suite.glob("*.py"))))
            for mode, results in seen.items():
                self.assertEqual(len(results), 1, f"{mode} leaked state across runs: {results}")
            report, exclude, block = (next(iter(seen[m])) for m in s.MODES)
            self.assertEqual(report[0], 0)
            self.assertEqual(exclude[:2], (1, "FAILED"))
            self.assertEqual(exclude[2], "XFAIL")
            self.assertEqual(block[:2], (1, "FAILED"))
            self.assertNotEqual(report, exclude)
            self.assertNotEqual(report, block)


if __name__ == "__main__":
    unittest.main()
