"""TQ-100e-1: enforcement mode is one of three values chosen by explicit configuration.

Red until ``scripts/ac_store/enforcement_mode.py`` exists and the pytest plugin
(scripts/ac_store/pytest_ac_enforcement.py) consumes the resolved mode.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100e_1_support as s

REPO_ROOT = sup.REPO_ROOT
TEMPLATE_CONFIG = REPO_ROOT / "templates" / "scripts" / "commit_guardian" / "commit_guardian.json"


def _mod():
    from scripts.ac_store import enforcement_mode  # noqa: PLC0415
    return enforcement_mode


class TestEnforcementMode(unittest.TestCase):
    def test_ac1_mode_is_exactly_one_of_the_three_values(self):
        # covers: TQ-100e-1
        # angle: criterion
        """AC-1: the active mode is exactly one of report-only, exclude-unbuilt, blocking."""
        m = _mod()
        self.assertEqual(tuple(m.VALID_MODES), s.MODES)
        self.assertEqual(m.ENV_VAR, s.ENV_VAR)
        with sup.tempdir() as t:
            for mode in s.MODES:
                cfg = s.write_config(Path(t) / f"{mode}.json", mode)
                self.assertEqual(m.resolve_enforcement_mode(env={}, config_path=cfg), mode)
                self.assertEqual(
                    m.resolve_enforcement_mode(env={s.ENV_VAR: mode}, config_path=None), mode
                )

    def test_ac1_env_override_beats_config_in_both_directions(self):
        # covers: TQ-100e-1
        # angle: discrimination
        """AC-1: env wins over the file; distinct values so ignoring either source fails."""
        m = _mod()
        with sup.tempdir() as t:
            cfg_block = s.write_config(Path(t) / "b.json", "blocking")
            cfg_report = s.write_config(Path(t) / "r.json", "report-only")
            self.assertEqual(
                m.resolve_enforcement_mode(env={s.ENV_VAR: "report-only"}, config_path=cfg_block),
                "report-only",
            )
            self.assertEqual(
                m.resolve_enforcement_mode(env={s.ENV_VAR: "blocking"}, config_path=cfg_report),
                "blocking",
            )

    def test_ac1_unrecognized_value_is_rejected_naming_the_three_modes(self):
        # covers: TQ-100e-1
        # angle: failure
        """AC-1: a bad value (env or config) raises, names all three modes, never falls back."""
        m = _mod()
        bad_values = ["strict", "report_only", "none", "exclude"]
        with sup.tempdir() as t:
            for bad in bad_values:
                with self.subTest(source="env", value=bad):
                    with self.assertRaises(m.EnforcementModeError) as cm:
                        m.resolve_enforcement_mode(env={s.ENV_VAR: bad}, config_path=None)
                    for mode in s.MODES:
                        self.assertIn(mode, str(cm.exception))
                with self.subTest(source="config", value=bad):
                    cfg = s.write_config(Path(t) / f"{bad}.json", bad)
                    with self.assertRaises(m.EnforcementModeError) as cm:
                        m.resolve_enforcement_mode(env={}, config_path=cfg)
                    for mode in s.MODES:
                        self.assertIn(mode, str(cm.exception))
            # a bad env value is not rescued by a valid config value
            good = s.write_config(Path(t) / "good.json", "report-only")
            with self.assertRaises(m.EnforcementModeError):
                m.resolve_enforcement_mode(env={s.ENV_VAR: "strict"}, config_path=good)
        self.assertTrue(issubclass(m.EnforcementModeError, ValueError))

    def test_ac1_mode_does_not_depend_on_the_current_date(self):
        # covers: TQ-100e-1
        # angle: boundary
        """AC-1: same explicit config gives the same mode whatever the clock says."""
        m = _mod()
        import datetime as _dt
        import time

        with sup.tempdir() as t:
            cfg = s.write_config(Path(t) / "c.json", "exclude-unbuilt")
            unset = s.write_config(Path(t) / "u.json", None)
            for fake_now in (1_577_836_800.0, 4_102_444_800.0):  # 2020-01-01, 2100-01-01
                with mock.patch.object(time, "time", return_value=fake_now):
                    self.assertEqual(
                        m.resolve_enforcement_mode(env={}, config_path=cfg), "exclude-unbuilt"
                    )
                    self.assertEqual(
                        m.resolve_enforcement_mode(env={}, config_path=unset), "report-only"
                    )
        self.assertTrue(_dt)

    def test_ac1_plugin_consumes_the_config_file_mode_in_the_run_outcome(self):
        # covers: TQ-100e-1
        # angle: reachability
        """AC-1: real pytest session; the config-file mode decides the exit status."""
        with sup.tempdir() as t:
            root = Path(t)
            store, _suite, paths = s.make_suite(root, {"shipped": s.DONE_AC})
            report = s.write_config(root / "report.json", "report-only")
            block = s.write_config(root / "block.json", "blocking")
            res_block = s.run(paths, store, config=block)
            res_report = s.run(paths, store, config=report)
            self.assertEqual(res_block.returncode, 1, res_block.stdout)
            self.assertEqual(sup.outcomes(res_block).get("test_shipped"), "FAILED", res_block.stdout)
            self.assertEqual(res_report.returncode, 0, res_report.stdout)

    def test_ac1_plugin_rejects_an_unrecognized_value_and_does_not_fall_back(self):
        # covers: TQ-100e-1
        # angle: reachability
        """AC-1: bad env value aborts a real session (even an all-passing suite), naming the modes."""
        with sup.tempdir() as t:
            root = Path(t)
            store, _suite, paths = s.make_suite(root, {}, passing=("fine",))
            res = s.run(paths, store, mode="strict")
            self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("PASSED", res.stdout)
            for mode in s.MODES:
                self.assertIn(mode, res.stdout + res.stderr)
            # control: a valid value on the same suite passes
            ok = s.run(paths, store, mode="blocking")
            self.assertEqual(ok.returncode, 0, ok.stdout)
            self.assertEqual(sup.outcomes(ok), {"test_fine": "PASSED"})

    def test_ac1_repo_config_declares_an_explicit_opt_in_mode(self):
        # covers: TQ-100e-1
        # angle: real_artifact
        """AC-1/IT: the committed guardian config names the mode explicitly (not report-only),
        so the repo's own suite keeps enforcing done-AC failures once the default is report-only."""
        data = json.loads(TEMPLATE_CONFIG.read_text(encoding="utf-8"))
        mode = data.get("testing_quality", {}).get("enforcement_mode")
        self.assertIn(mode, ("exclude-unbuilt", "blocking"), data.get("testing_quality"))


if __name__ == "__main__":
    unittest.main()
