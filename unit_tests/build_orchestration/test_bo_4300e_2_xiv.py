"""
MODULE: unit_tests/build_orchestration/test_bo_4300e_2_xiv.py
AC: BO-4300e-2-xiv -- A link to a folder at the top of a workspace is removed as a link, so
clearing finishes on every platform.

Real-subprocess proof against the DEPLOYED maker (helpers from test_bo_4300e_2.py). The workspace
gets two top-level links: one to a folder inside it (the `.gemini -> .leafcutter/gemini` shape
that stopped a real clearing on 2026-12-15) and one to a folder outside it that holds a file. The
clearing must answer ok with nothing left, and must never reach through a link to delete its target.
POSIX only: on Windows a directory link is removed with os.rmdir, which the defect never touched.

DECISION HISTORY
====================================================================
- 2026-12-15 [quick-fix/BO-4300e-2-xiv]: Created the red baseline.
====================================================================
"""
from __future__ import annotations

import hashlib
import os
import unittest
from pathlib import Path

from unit_tests.build_orchestration.test_bo_4300e_2 import WorkspaceCase

INSIDE_LINK = ".linked-inside"
OUTSIDE_LINK = "linked-outside"


@unittest.skipIf(os.name == "nt", "POSIX defect: Windows removes directory links with os.rmdir")
class TestTopLevelFolderLinks(WorkspaceCase):
    def test_top_level_folder_links_are_removed_as_links_and_the_clear_finishes(self):
        # covers: BO-4300e-2-xiv
        # angle: criterion
        """The clearing of a workspace whose top holds folder links answers ok, leaves nothing at the
        location, and leaves the outside link's target folder and file unchanged."""
        ws = self.ensure("alpha")
        inside_target = ws / ".leafcutter" / "linked-target"
        inside_target.mkdir(parents=True)
        (inside_target / "inside.txt").write_text("inside\n", encoding="utf-8", newline="\n")
        os.symlink(Path(".leafcutter") / "linked-target", ws / INSIDE_LINK, target_is_directory=True)

        outside = self.tmp / "outside-folder"
        outside.mkdir()
        kept = outside / "kept.txt"
        kept.write_text("must survive\n", encoding="utf-8", newline="\n")
        before = hashlib.sha256(kept.read_bytes()).hexdigest()
        os.symlink(outside, ws / OUTSIDE_LINK, target_is_directory=True)

        with open(ws / ".git" / "info" / "exclude", "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"{INSIDE_LINK}\n{OUTSIDE_LINK}\n")

        res = self.remove(ws)

        self.assertEqual(res["answer"].get("status"), "ok", msg=f"{res}")
        self.assertEqual(res["exit_code"], 0, msg=f"{res}")
        self.assertNotIn("Not a directory", res["stderr"], msg=f"{res}")
        self.assertFalse(os.path.lexists(ws), msg=f"something of the workspace remains at {ws}")
        self.assertTrue(kept.is_file(), msg="the clearing deleted a file through a link")
        self.assertEqual(hashlib.sha256(kept.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
