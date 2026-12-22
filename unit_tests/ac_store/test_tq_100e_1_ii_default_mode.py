"""TQ-100e-1-ii: with no explicit configuration the mode is report-only."""

from __future__ import annotations

import unittest
from pathlib import Path

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100e_1_support as s


def _mod():
    from scripts.ac_store import enforcement_mode  # noqa: PLC0415
    return enforcement_mode


class TestDefaultMode(unittest.TestCase):
    def test_ac1_no_config_and_no_env_resolves_to_report_only(self):
        # covers: TQ-100e-1-ii
        # angle: criterion
        """AC-1: the documented constant is the only no-config behaviour."""
        m = _mod()
        self.assertEqual(m.DEFAULT_MODE, "report-only")
        with sup.tempdir() as t:
            root = Path(t)
            no_key = s.write_config(root / "nokey.json", None)
            self.assertEqual(m.resolve_enforcement_mode(env={}, config_path=no_key), "report-only")
            self.assertEqual(
                m.resolve_enforcement_mode(env={}, config_path=root / "missing.json"), "report-only"
            )
            self.assertEqual(m.resolve_enforcement_mode(env={}, config_path=None) in s.MODES, True)

    def test_ac1_absence_never_yields_exclude_unbuilt_or_blocking(self):
        # covers: TQ-100e-1-ii
        # angle: boundary
        """AC-1: an unrelated env var or empty testing_quality section is still 'unconfigured'."""
        m = _mod()
        with sup.tempdir() as t:
            cfg = Path(t) / "empty_section.json"
            import json as _json
            cfg.write_text(_json.dumps({"testing_quality": {}}), encoding="utf-8")
            env = {"LEAFCUTTER_SOMETHING_ELSE": "blocking"}
            self.assertEqual(m.resolve_enforcement_mode(env=env, config_path=cfg), "report-only")

    def test_ac1_unconfigured_real_session_is_not_blocked(self):
        # covers: TQ-100e-1-ii
        # angle: reachability
        """AC-1: real pytest with neither env nor key (or no config file) exits 0, results visible."""
        with sup.tempdir() as t:
            root = Path(t)
            store, _suite, paths = s.make_suite(root, {"shipped": s.DONE_AC, "untagged": None})
            no_key = s.write_config(root / "nokey.json", None)
            for cfg in (no_key, root / "does_not_exist.json"):
                res = s.run(paths, store, config=cfg)
                self.assertEqual(res.returncode, 0, res.stdout)
                self.assertEqual(
                    set(sup.outcomes(res)), {"test_shipped", "test_untagged"}, res.stdout
                )

    def test_ac1_opting_in_through_the_same_config_does_block_control(self):
        # covers: TQ-100e-1-ii
        # angle: discrimination
        """AC-1 control: the exit-0 above is due to the missing key, not a dead gate."""
        with sup.tempdir() as t:
            root = Path(t)
            store, _suite, paths = s.make_suite(root, {"shipped": s.DONE_AC})
            res = s.run(paths, store, config=s.write_config(root / "block.json", "blocking"))
            self.assertEqual(res.returncode, 1, res.stdout)
            quiet = s.run(paths, store, config=s.write_config(root / "quiet.json", "report-only"))
            self.assertEqual(quiet.returncode, 0, quiet.stdout)


if __name__ == "__main__":
    unittest.main()
