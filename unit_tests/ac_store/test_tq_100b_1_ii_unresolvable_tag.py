"""TQ-100b-1-ii: a test tagged with an AC id absent from the store is enforced.

Red until the dangling-tag records ({test_id, covers_tag}) are exposed by the
plugin and consumed by the TQ-100c-2 pre-pytest linkage-integrity check.  The
names assumed for those two not-yet-existing surfaces are:

  * ``scripts.ac_store.pytest_ac_enforcement.unresolved_tag_records()``
  * ``python -m scripts.ac_store.linkage_integrity_check --records F --ac-store-root S``
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup

ABSENT = "ZZ-9991-absent"


class TestUnresolvableTag(unittest.TestCase):
    def _suite(self, tmp: Path, statuses: dict[str, str], tags: dict[str, str]):
        store = sup.make_store(tmp / "store", statuses)
        suite = tmp / "suite"
        suite.mkdir()
        paths = [sup.write_failing_test(suite, name, ac) for name, ac in tags.items()]
        return store, suite, paths

    def test_failing_test_with_unresolvable_covers_tag_drives_the_run_non_passing(self):
        # covers: TQ-100b-1-ii
        # angle: criterion
        """An unresolvable tag is unlinked: the failure is real and the run exits non-zero."""
        with sup.tempdir() as t:
            store, suite, paths = self._suite(Path(t), {"ZZ-1-known": "todo"}, {"dangling": ABSENT})
            res = sup.run_pytest(paths, store)
            self.assertNotEqual(res.returncode, 0, res.stdout)
            self.assertEqual(sup.outcomes(res), {"test_dangling": "FAILED"}, res.stdout)
            self.assertNotIn("XFAIL", res.stdout)

    def test_unresolvable_tag_never_downgrades_a_failure_to_informational(self):
        # covers: TQ-100b-1-ii
        # angle: failure
        """Done / todo / unresolvable tags side by side: only the todo one is informational."""
        with sup.tempdir() as t:
            store, suite, paths = self._suite(
                Path(t),
                {"ZZ-2-done": "done", "ZZ-3-todo": "todo"},
                {"done_case": "ZZ-2-done", "todo_case": "ZZ-3-todo", "absent_case": ABSENT},
            )
            res = sup.run_pytest(paths, store)
            self.assertEqual(
                sup.outcomes(res),
                {"test_done_case": "FAILED", "test_todo_case": "XFAIL", "test_absent_case": "FAILED"},
                res.stdout,
            )
            self.assertEqual(res.returncode, 1, res.stdout)

    def test_enforcement_decision_reached_through_the_pytest_plugin_entry_point(self):
        # covers: TQ-100b-1-ii
        # angle: reachability
        """Real pytest subprocess: same non-passing verdict under several orderings / seeds."""
        with sup.tempdir() as t:
            store, suite, paths = self._suite(
                Path(t), {"ZZ-3-todo": "todo"}, {"absent_case": ABSENT, "todo_case": "ZZ-3-todo"}
            )
            verdicts = set()
            for order in sup.permutations(paths, 2):
                res = sup.run_pytest(order, store)
                verdicts.add((res.returncode, tuple(sorted(sup.outcomes(res).items()))))
            for seed in ("1", "2"):
                try:
                    import pytest_randomly  # noqa: F401
                except ImportError:
                    break
                res = sup.run_pytest(paths, store, ["-p", "randomly", f"--randomly-seed={seed}"])
                verdicts.add((res.returncode, tuple(sorted(sup.outcomes(res).items()))))
            self.assertEqual(
                verdicts,
                {(1, (("test_absent_case", "FAILED"), ("test_todo_case", "XFAIL")))},
            )

    def test_dangling_tag_set_is_consumed_by_the_linkage_integrity_check(self):
        # covers: TQ-100b-1-ii
        # angle: seam
        """REAL producer records from a real session piped into the REAL integrity check."""
        driver = (
            "import json, sys, pytest\n"
            "rc = pytest.main(sys.argv[2:] + ['-q', '-p', 'no:cacheprovider'])\n"
            "from scripts.ac_store import pytest_ac_enforcement as p\n"
            "json.dump(p.unresolved_tag_records(), open(sys.argv[1], 'w'))\n"
        )
        with sup.tempdir() as t:
            tmp = Path(t)
            store, suite, paths = self._suite(tmp, {"ZZ-3-todo": "todo"}, {"absent_case": ABSENT})
            out = tmp / "records.json"
            import os
            env = {**os.environ, "LEAFCUTTER_AC_STORE_ROOT": str(store)}
            env.pop("AC_ENFORCE_STRICT", None)
            prod = subprocess.run(
                [sys.executable, "-c", driver, str(out), str(paths[0]),
                 f"--rootdir={sup.REPO_ROOT}", f"--config-file={sup.REPO_ROOT / 'pytest.ini'}"],
                capture_output=True, text=True, timeout=120, env=env, cwd=str(sup.REPO_ROOT),
            )
            self.assertEqual(prod.returncode, 0, prod.stdout + prod.stderr)
            records = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual([r["covers_tag"] for r in records], [ABSENT], records)
            self.assertIn("test_absent_case", records[0]["test_id"])

            cmd = [sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
                   "--records", str(out), "--ac-store-root", str(store)]
            bad = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=str(sup.REPO_ROOT))
            self.assertNotEqual(bad.returncode, 0, bad.stdout + bad.stderr)
            self.assertIn(ABSENT, bad.stdout + bad.stderr)

            # control: an empty dangling set is not a violation
            sup.records_json(out, [])
            ok = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=str(sup.REPO_ROOT))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)


    def test_pre_pytest_check_reads_the_dangling_tag_from_the_tree_and_the_run_names_it(self):
        # covers: TQ-100b-1-ii
        # angle: reachability
        # must_catch: the dangling tag is known only inside the pytest session
        """The integrity check, run before any pytest session with only the test
        tree, flags the dangling tag; the session's own summary names it too."""
        with sup.tempdir() as t:
            store, suite, paths = self._suite(Path(t), {"ZZ-3-todo": "todo"}, {"absent_case": ABSENT})
            cmd = [sys.executable, "-m", "scripts.ac_store.linkage_integrity_check",
                   "--test-root", str(suite), "--ac-store-root", str(store)]
            bad = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=str(sup.REPO_ROOT))
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
            self.assertIn(ABSENT, bad.stdout)
            self.assertIn("test_absent_case", bad.stdout)

            res = sup.run_pytest(paths, store)
            self.assertIn(f"covers {ABSENT}, which is absent from the AC store", res.stdout)

            # control: the same tree with the tag pointing at a real AC is clean
            sup.write_failing_test(suite, "absent_case", "ZZ-3-todo")
            ok = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=str(sup.REPO_ROOT))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)


    def test_an_ac_without_work_status_exists_and_a_missing_tree_is_refused(self):
        # covers: TQ-100b-1-ii
        # angle: boundary
        # must_catch: existence decided by the work_status cache, so a real AC with no work_status reads as dangling
        """A tag naming a real AC that has no work_status is not dangling (and its
        failing test stays enforced); a --test-root that does not exist is an
        error, not a clean pass over nothing."""
        with sup.tempdir() as t:
            store, suite, paths = self._suite(Path(t), {"ZZ-5-known": "todo"}, {"no_status": "ZZ-5-nostatus"})
            (store / "fake-domain" / "ZZ-5-nostatus.yaml").write_text(
                "id: ZZ-5-nostatus\ntitle: Synthetic AC\nstatus: active\ncriteria: x\n", encoding="utf-8"
            )
            base = [sys.executable, "-m", "scripts.ac_store.linkage_integrity_check", "--ac-store-root", str(store)]
            ok = subprocess.run(base + ["--test-root", str(suite)], capture_output=True, text=True,
                                timeout=120, cwd=str(sup.REPO_ROOT))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("read 1 covers tag(s)", ok.stdout)

            res = sup.run_pytest(paths, store)
            self.assertNotEqual(res.returncode, 0, res.stdout)
            self.assertNotIn("absent from the AC store", res.stdout)

            missing = subprocess.run(base + ["--test-root", str(Path(t) / "no-such-tree")], capture_output=True,
                                     text=True, timeout=120, cwd=str(sup.REPO_ROOT))
            self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)


if __name__ == "__main__":
    unittest.main()
