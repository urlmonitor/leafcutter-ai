"""
MODULE: unit_tests/build_orchestration/test_bo4500a_5_vi_bo210c2_against_the_step.py
GOAL: BO-4500a-5-vi -- BO-210c-2's retry regression (a fixer that never settles must not loop
      the commit) is proven against the REAL shared step, bounded by the configured
      max_automated_fix_retries, before the skills defer to it.

Drives the real templates/scripts/commit_changes.py as a subprocess against a real scratch
repository (the BO-4500a-3 support harness), exactly like test_bo4500a_3_ii_bounded_retry.py.

STATE TODAY (stated plainly): this test is GREEN against today's step. BO-4500a-3 already
put the retry ceiling in the step and config/commit_step.json, and that is the AC's
precondition ("present in the shared step ... before the skill is moved"). It is a
must-not-regress guard: it goes red if the step stops bounding re-runs by the configured
ceiling, which would leave the migrated skills with no budget at all.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bo4500a3_support import CONFIG_ENV, install_checks, package_ceiling_config, run_count, scenario3  # noqa: E402

# BO-210c-2 contract: after a fixer, the commit is re-run; a failure that persists is surfaced,
# never re-dispatched without limit. A fixer that rewrites a.py on every run never settles.
_NEVER_SETTLES = (
    "ran format-py\n"
    'echo "formatted $n" > a.py\n'
    "report format-py Failed\n"
    "echo '- files were modified by this hook'\n"
    "exit 1\n"
)


class TestBo210c2RetryAgainstTheStep(unittest.TestCase):
    def test_bo210c2_regression_tests_run_against_the_step(self):
        # covers: BO-4500a-5-vi
        # angle: seam
        """The never-settling-fixer regression stops at 1 + the configured ceiling runs, surfaced.

        Wrong versions caught: a ceiling hard-coded in the step (the disposable-config runs
        would still show the default's run count); retrying until the fixer settles (unbounded
        runs); retrying once only, the old skill-level rule (default run count would be 2).
        Control: the package default is 3, distinct from the overridden values 1 and 5.
        """
        default = package_ceiling_config().get("max_automated_fix_retries")
        self.assertEqual(default, 3, "config/commit_step.json must default max_automated_fix_retries to 3")
        for ceiling, override in ((default, False), (1, True), (5, True)):
            with self.subTest(ceiling=ceiling):
                sc = scenario3(self)
                if override:
                    config = dict(package_ceiling_config())
                    config["max_automated_fix_retries"] = ceiling
                    disposable = sc.scratch / "commit_step.json"
                    disposable.write_text(json.dumps(config), encoding="utf-8")
                    sc.env[CONFIG_ENV] = str(disposable)
                install_checks(sc, _NEVER_SETTLES)
                baseline_commits = sc.commit_count()

                answer = sc.run_step(["a.py"])

                self.assertEqual(run_count(sc), 1 + ceiling, f"expected exactly {1 + ceiling} runs")
                self.assertEqual(answer.get("status"), "hook_failed", answer)
                self.assertEqual(answer.get("reason_code"), "check_unsettled", answer)
                self.assertEqual(answer.get("hook_name"), "format-py", answer)
                self.assertEqual(sc.commit_count(), baseline_commits, "a commit was recorded")


if __name__ == "__main__":
    unittest.main()
