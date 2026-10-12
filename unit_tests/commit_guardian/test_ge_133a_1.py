"""
MODULE: unit_tests/commit_guardian/test_ge_133a_1.py
COVERS: GE-133a-1 -- only the location the configuration declares
    (folder_density.set_aside_locations) is set aside from the folder-density
    check; look-alike folders are still judged; an unreadable declaration sets
    nothing aside and says so; an empty one sets nothing aside and says nothing.

Every test drives a real ``git commit`` in a scratch repository whose
pre-commit hook runs the DEPLOYED check copied from the shared reference
layout (read-only). The declaration is varied only in the scratch copy of
commit_guardian.json (written with json.dumps, never hand-typed). No test
spawns build.py.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.suite_performance._shared_layout_producer import get_or_produce_shared_layout  # noqa: E402
import _ge_133a_1_harness as h  # noqa: E402

NEW_FAMILY = f"{h.STORE}/guardrail-engine/GE-999-brand-new-family"
OUTSIDE = ["templates/acceptance-criteria", "unit_tests/acceptance-criteria", "docs/acceptance-criteria-archive"]
DECLARED = [{"path": f"{h.STORE}/", "ground": h.GROUND}]


# The marker + usefixtures pair makes the class a declared read-only consumer
# of the shared reference layout (a unittest.TestCase cannot take a fixture).
@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
class _Case(unittest.TestCase):
    def scratch(self) -> h.Scratch:
        tmp = tempfile.TemporaryDirectory(prefix="ge133a1_")
        self.addCleanup(tmp.cleanup)
        return h.Scratch(get_or_produce_shared_layout(), Path(tmp.name))


class TestGe133a1(_Case):
    def test_store_crossing_and_new_family_commit_without_declaration_edit(self) -> None:
        # covers: GE-133a-1
        # angle: discrimination
        """Arm 1. Store folder 15 -> 19 and a new 20-file family: the commit
        completes and the configuration is byte-identical afterwards. Catches
        naming the folders individually / appending to the declaration at run
        time (byte comparison) and a check that ignores the declaration."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        s.parent_revision({h.STORE_FOLDER: 15})
        before = s.config_bytes()
        s.write(h.STORE_FOLDER, "added", 4)
        s.write(NEW_FAMILY, "rec", 20)
        code, out = s.commit()
        self.assertEqual(0, code, msg=out)
        self.assertEqual(before, s.config_bytes(), "configuration changed during the commit")
        self.assertEqual({}, h.too_dense(out), msg=out)

    def test_lookalike_folders_outside_store_are_still_judged(self) -> None:
        # covers: GE-133a-1
        # angle: discrimination
        """Arm 2. Three look-alike folders 15 -> 16 are named at 16; the store
        folder (15 -> 19) is not. Catches name-matching excluded_dirs, string
        prefix matching, and skipping everything under docs/."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        s.parent_revision({h.STORE_FOLDER: 15, **{f: 15 for f in OUTSIDE}})
        for f in OUTSIDE:
            s.write(f, "added", 1)
        s.write(h.STORE_FOLDER, "added", 4)
        code, out = s.commit()
        self.assertNotEqual(0, code, msg=out)
        self.assertEqual({f: 16 for f in OUTSIDE}, h.too_dense(out), msg=out)

    def test_absent_declaration_judges_and_says_so(self) -> None:
        # covers: GE-133a-1
        # angle: failure
        """Arm 3a. Key removed: refused, store folder named at 19 and not as
        set aside, output says the declaration could not be read and names the
        file and key it looked in. Catches fail-open, a default list supplied
        by config.py, and reporting absence like an empty list."""
        s = self.scratch()
        s.set_declaration(h.REMOVE)
        s.parent_revision({h.STORE_FOLDER: 15})
        s.write(h.STORE_FOLDER, "added", 4)
        code, out = s.commit()
        self.assertNotEqual(0, code, msg=out)
        self.assertEqual({h.STORE_FOLDER: 19}, h.too_dense(out), msg=out)
        self.assertIn("could not be read", out)
        self.assertIn("commit_guardian.json", out)
        self.assertIn("set_aside_locations", out)
        for line in out.splitlines():
            if h.STORE_FOLDER in line:
                self.assertNotRegex(line.lower(), r"set[ -]aside", msg=line)

    def test_malformed_declaration_judges_and_names_the_entry(self) -> None:
        # covers: GE-133a-1
        # angle: failure
        """Arm 3b. A single entry naming no location: refused the same way,
        output says it could not be interpreted and names the offending entry
        (a distinctive ground marks it). Catches honouring/ignoring the entry."""
        s = self.scratch()
        s.set_declaration([{"ground": "MARKER-ENTRY-WITHOUT-PATH"}])
        s.parent_revision({h.STORE_FOLDER: 15})
        s.write(h.STORE_FOLDER, "added", 4)
        code, out = s.commit()
        self.assertNotEqual(0, code, msg=out)
        self.assertEqual({h.STORE_FOLDER: 19}, h.too_dense(out), msg=out)
        self.assertIn("could not be interpreted", out)
        self.assertIn("MARKER-ENTRY-WITHOUT-PATH", out)

    def test_empty_declaration_judges_without_claiming_unreadable(self) -> None:
        # covers: GE-133a-1
        # angle: discrimination
        """Arm 4, negative control (green today by design). Empty list: refused,
        store folder named, no claim of unreadability. Catches hard-coding the
        store path and reporting empty as unreadable."""
        s = self.scratch()
        s.set_declaration([])
        s.parent_revision({h.STORE_FOLDER: 15})
        s.write(h.STORE_FOLDER, "added", 4)
        code, out = s.commit()
        self.assertNotEqual(0, code, msg=out)
        self.assertEqual({h.STORE_FOLDER: 19}, h.too_dense(out), msg=out)
        self.assertNotIn("could not be read", out)
        self.assertNotIn("could not be interpreted", out)

    def test_set_aside_follows_the_declared_location_not_a_built_in_path(self) -> None:
        # covers: GE-133a-1
        # angle: discrimination
        """Arm 5. Declaration names only records/criteria/: the store folder
        (15 -> 19) is the only folder named; the declared-location folder
        (15 -> 19) is not. Catches a hard-coded docs/acceptance-criteria/."""
        s = self.scratch()
        declared_folder = "records/criteria/feature-one"
        s.set_declaration([{"path": "records/criteria/", "ground": h.GROUND}])
        s.parent_revision({h.STORE_FOLDER: 15, declared_folder: 15})
        s.write(h.STORE_FOLDER, "added", 4)
        s.write(declared_folder, "added", 4)
        code, out = s.commit()
        self.assertNotEqual(0, code, msg=out)
        self.assertEqual({h.STORE_FOLDER: 19}, h.too_dense(out), msg=out)

    def test_ge_133a_1_reachable_from_entry_point(self) -> None:
        # covers: GE-133a-1
        # angle: reachability
        """Entry point: run_hook.py dispatching check_folder_density.py as the
        pre-commit hook does (subprocess, real argv), over a real staged set.
        With the declaration set, the store crossing exits 0; with it removed,
        exits 1 -- the declaration's result is consumed in control flow."""
        s = self.scratch()
        s.set_declaration(DECLARED)
        s.parent_revision({h.STORE_FOLDER: 15})
        s.write(h.STORE_FOLDER, "added", 4)
        code, out = s.run_check_directly()
        self.assertEqual(0, code, msg=out)
        s.set_declaration(h.REMOVE)
        code, out = s.run_check_directly()
        self.assertEqual(1, code, msg=out)
        self.assertEqual({h.STORE_FOLDER: 19}, h.too_dense(out), msg=out)


if __name__ == "__main__":
    unittest.main()
