"""
MODULE: unit_tests/build_orchestration/test_bo_4300b_2_v.py
AC: BO-4300b-2-v -- a workspace gets the package submodule from the main checkout's own copy, not
    over the network.
Real-subprocess proof against the DEPLOYED maker (real temp repos, real bare hubs, a real git
submodule, no git mock). Red baseline: the maker runs a bare ``git submodule update --init``, which
clones the whole package from the .gitmodules address even though the main checkout already holds
the recorded commit (DIAGraph 2026-12-16: about 50 s of a 124 s ensure, cloning 70 MB from GitHub).
Moving the package hub away after the main checkout is set up tells a local seed apart from a
network fetch: both yield the same files, only the seed succeeds without the hub.

DECISION HISTORY
====================================================================
- 2026-12-17 [test-writer/BO-4300b-2-v]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from unit_tests.build_orchestration._bo_4300b_2_adopter_fixtures import (
    PACKAGE_DIR,
    PACKAGE_MARKER,
    PACKAGE_STAMP,
    ensure,
    git,
    make_adopter,
)


def _out(args: list[str], cwd: Path) -> str:
    return git(args, cwd).stdout.strip()


class TestBO4300b2vSubmoduleSeededFromMainCheckout(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="bo4300b2v-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_submodule_is_seeded_from_the_main_checkout_when_its_address_is_unreachable(self):
        # covers: BO-4300b-2-v
        # angle: criterion
        """The package hub is gone: ensure still fills the submodule, from the main checkout's store."""
        shop = make_adopter(self.tmp / "seed")
        declared = str(shop["package_hub"])
        shop["package_hub"].rename(shop["package_hub"].with_name("package-hub-moved.git"))

        res = ensure(shop["project"])
        ans = res["answer"]
        self.assertEqual(ans.get("status"), "ok", f"{ans}\n{res['stderr'][-3000:]}")
        ws = Path(ans["workspace_path"])
        sub = ws / PACKAGE_DIR
        self.assertTrue((sub / PACKAGE_MARKER).is_file(), "package submodule was not initialised")
        self.assertIn(PACKAGE_STAMP, (ws / "INSTALLED_MARKER.txt").read_text(encoding="utf-8"))
        self.assertEqual(_out(["rev-parse", "HEAD"], sub), _out(["rev-parse", f"HEAD:{PACKAGE_DIR}"], ws))
        self.assertEqual(_out(["remote", "get-url", "origin"], sub), declared,
                         "the submodule's origin must be the .gitmodules address, not the main checkout")
        self.assertEqual(_out(["config", "--get", f"submodule.{PACKAGE_DIR}.url"], ws), declared)
        self.assertEqual(_out(["status", "--porcelain"], sub), "", "the submodule's tree is not clean")
        git_dir = Path(_out(["rev-parse", "--absolute-git-dir"], sub)).resolve()
        self.assertTrue(git_dir.is_relative_to(ws.resolve()), f"submodule git dir {git_dir} is outside {ws}")
        self.assertFalse((git_dir / "objects" / "info" / "alternates").exists(),
                         "the submodule borrows objects from another store (alternates link)")

    def test_submodule_is_fetched_from_its_address_when_the_main_checkout_lacks_the_recorded_commit(self):
        # covers: BO-4300b-2-v
        # angle: boundary
        """shop records a package commit only the hub holds: the submodule is fetched from the hub as before."""
        shop = make_adopter(self.tmp / "lag")
        other = self.tmp / "lag" / "src" / "package-other"
        git(["clone", "-q", str(shop["package_hub"]), str(other)], other.parent)
        (other / "NEWER.txt").write_text("a package commit the main checkout never fetched\n", encoding="utf-8")
        git(["add", "NEWER.txt"], other)
        git(["commit", "-q", "-m", "newer package commit"], other)
        git(["push", "-q", "origin", "HEAD:main"], other)
        newer = _out(["rev-parse", "HEAD"], other)
        project = shop["project"]
        git(["update-index", "--cacheinfo", f"160000,{newer},{PACKAGE_DIR}"], project)
        git(["commit", "-q", "-m", "record a newer package commit"], project)
        git(["push", "-q", "origin", "HEAD:main"], project)

        res = ensure(project)
        ans = res["answer"]
        self.assertEqual(ans.get("status"), "ok", f"{ans}\n{res['stderr'][-3000:]}")
        sub = Path(ans["workspace_path"]) / PACKAGE_DIR
        self.assertEqual(_out(["rev-parse", "HEAD"], sub), newer)
        self.assertTrue((sub / "NEWER.txt").is_file())
        self.assertEqual(_out(["remote", "get-url", "origin"], sub), str(shop["package_hub"]))


if __name__ == "__main__":
    unittest.main()
