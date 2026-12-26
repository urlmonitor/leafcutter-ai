"""
MODULE: test_ac_limits_staged_path_matching
GOAL: The AC tree-limit hook finds the records of the staged files whatever
    separator the record paths use, and says so when it finds none.
BUSINESS CONTEXT: On Windows the hook compared backslash record paths with git's
    forward-slash paths, matched nothing and passed 34 children under a cap of 5
    without a word (KI-CG-20261221-ac-limits-path-separator-blind-on-windows).
ARCHITECTURE: Calls main() with the store and the staged list patched. Record
    paths are pure paths, so the Windows case also runs on Linux.
"""

from __future__ import annotations

import importlib.util as _ilu
import io
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

_CANONICAL = (
    Path(__file__).parents[2] / "templates" / "scripts" / "commit_guardian" / "check_ac_limits.py"
)
_AC_DIR = "docs/acceptance-criteria/demo"
_NAME = "check_ac_limits_pathmatching"

_spec = _ilu.spec_from_file_location(_NAME, _CANONICAL)
assert _spec is not None and _spec.loader is not None
_mod = _ilu.module_from_spec(_spec)
sys.modules[_NAME] = _mod
_spec.loader.exec_module(_mod)


class TestStagedPathMatching(unittest.TestCase):
    """Staged paths from git (forward slashes) are matched to loaded records."""

    def _run_main(self, children: int, flavour: type, staged: str) -> tuple[int, str]:
        """Run main() on one L1 with *children* L2 records.

        Args:
            children: Number of L2 children under the parent.
            flavour: Pure path class used for each record's source_path.
            staged: File stem of the one staged AC file.

        Returns:
            The exit code and the captured stderr.
        """
        ids = ["DMO-100a"] + [f"DMO-100a-{n}" for n in range(1, children + 1)]
        nodes = [
            _mod.AcNode(
                ac_id=ac_id,
                level="L1" if ac_id == "DMO-100a" else "L2",
                source_path=flavour(f"C:/repo/{_AC_DIR}/{ac_id}.yaml"),
            )
            for ac_id in ids
        ]
        err = io.StringIO()
        with (
            mock.patch.object(
                _mod, "_get_staged_ac_paths", return_value=[f"{_AC_DIR}/{staged}.yaml"]
            ),
            mock.patch.object(_mod, "_find_ac_store_root", return_value=Path(_AC_DIR)),
            mock.patch.object(_mod, "_load_ac_store", return_value=nodes),
            redirect_stderr(err),
        ):
            code = _mod.main()
        return code, err.getvalue()

    def test_cap_applies_when_record_paths_use_backslashes(self) -> None:
        # covers: ACS-100c-1-i
        # angle: criterion
        code, err = self._run_main(6, PureWindowsPath, "DMO-100a-1")

        self.assertEqual(code, 1, f"6 children under a cap of 5 passed. stderr: {err!r}")
        self.assertRegex(err, r"'DMO-100a'.*\b6\b.*\b5\b")

        control_code, control_err = self._run_main(5, PureWindowsPath, "DMO-100a-1")
        self.assertEqual(control_code, 0, control_err)

    def test_staged_files_without_a_record_are_reported_as_unchecked(self) -> None:
        # covers: ACS-100c-1-i
        # angle: failure
        unchecked = r"(?i)checked none|none\b.*\bchecked|\bno\b.*\bchecked"

        code, err = self._run_main(5, PurePosixPath, "OTHER-200")

        self.assertEqual(code, 0, err)
        self.assertRegex(err, unchecked)

        control_code, control_err = self._run_main(5, PurePosixPath, "DMO-100a-1")
        self.assertEqual(control_code, 0, control_err)
        self.assertNotRegex(control_err, unchecked)


if __name__ == "__main__":
    unittest.main()
