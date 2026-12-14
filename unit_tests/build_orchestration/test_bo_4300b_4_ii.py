"""
MODULE: unit_tests/build_orchestration/test_bo_4300b_4_ii.py
AC: BO-4300b-4-ii -- a project whose install command applies its own settings after the package
    build keeps them in a workspace whose shims it commits as links.
Real-filesystem proof: the package build's own install_shims (real committed-style relative links in a
temp project, no mock of the shim code) and the maker's own run_install_build (a real declared install
command run as a separate process). Red baseline: under the maker's copy request the build replaces a
committed link with a copy, so a post-build edit to the install output is not what the shim path shows
while the build runs; the maker's restore then puts the link back and the build record no longer
matches (reproduced in DIAGraph, leafcutter pin 68ab870e: check-output-drift refused
scripts/commit_guardian/commit_guardian.json "edited directly" after every workspace bootstrap).
Skipped, with the reason, where the OS denies symlink creation.

DECISION HISTORY
====================================================================
- 2026-12-09 [test-writer/BO-4300b-4-ii]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO = Path(__file__).resolve().parents[2]
for _p in (_REPO / "scripts", _REPO / "templates" / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import worktree_readiness as wr  # noqa: E402

_spec = importlib.util.spec_from_file_location("build_helpers", _REPO / "scripts" / "build_helpers.py")
assert _spec is not None and _spec.loader is not None  # noqa: S101
_bh = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("build_helpers", _bh)
_spec.loader.exec_module(_bh)

SHIM = Path("scripts") / "commit_guardian"
OUTPUT = Path(".leafcutter") / "scripts" / "commit_guardian"
LINK_TEXT = os.path.join("..", ".leafcutter", "scripts", "commit_guardian")
MAKER_ENV = {"LEAFCUTTER_SHIM_STRATEGY": "copy", "LEAFCUTTER_SHIM_KEEP_LINKS": "1"}


def _links_allowed(tmp: Path) -> bool:
    """True when this OS lets the test create a symbolic link."""
    probe = tmp / "probe-link"
    try:
        probe.symlink_to("missing")
    except OSError:
        return False
    probe.unlink()
    return True


def _project(tmp: Path, link_text: str = LINK_TEXT) -> Path:
    """A project holding the install output and its shim committed as a relative link to *link_text*."""
    (tmp / OUTPUT).mkdir(parents=True)
    (tmp / OUTPUT / "commit_guardian.json").write_text('{"hooks": ["package"]}\n', encoding="utf-8")
    (tmp / "elsewhere").mkdir()
    (tmp / "elsewhere" / "commit_guardian.json").write_text('{"hooks": ["foreign"]}\n', encoding="utf-8")
    (tmp / SHIM).parent.mkdir(parents=True)
    (tmp / SHIM).symlink_to(link_text, target_is_directory=True)
    return tmp


def _build_shims(target: Path) -> list[dict[str, str]]:
    """Run the package build's own shim step the way build.py runs it (force, configured output root)."""
    return _bh.install_shims(target, output_root=target / ".leafcutter", config={"output_root": ".leafcutter"},
                             force=True)


class TestBO4300b4iiCommittedLinksSurviveTheCopyBuild(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="bo4300b4ii-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        if not _links_allowed(self.tmp):
            self.skipTest("this OS denies symlink creation; git checks committed links out as files here")

    def test_copy_build_keeps_a_committed_link_so_a_post_build_edit_is_what_the_shim_shows(self):
        # covers: BO-4300b-4-ii
        # angle: criterion
        # must_catch: the maker's copy build replaces the committed link with a stale copy
        """Under the maker's request the committed link stays, and an edit to the output shows through it."""
        target = _project(self.tmp)
        with mock.patch.dict(os.environ, MAKER_ENV):
            results = _build_shims(target)
        shim = target / SHIM
        self.assertTrue(shim.is_symlink(), f"the committed link was replaced: {results}")
        self.assertEqual(os.readlink(shim), LINK_TEXT)
        (target / OUTPUT / "commit_guardian.json").write_text('{"hooks": ["package", "overlay"]}\n', encoding="utf-8")
        self.assertIn("overlay", (shim / "commit_guardian.json").read_text(encoding="utf-8"))
        kept = [r for r in results if r["canonical"] == SHIM.as_posix()]
        self.assertEqual([r["method"] for r in kept], ["kept (existing link)"], results)

    def test_a_link_that_leads_somewhere_else_is_still_replaced_by_a_copy(self):
        # covers: BO-4300b-4-ii
        # angle: boundary
        # must_catch: any existing link is kept, even one that does not lead to the shim's own output
        """A link into the project that does not lead to the shim's own output is not kept."""
        target = _project(self.tmp, link_text=os.path.join("..", "elsewhere"))
        with mock.patch.dict(os.environ, MAKER_ENV):
            _build_shims(target)
        shim = target / SHIM
        self.assertFalse(shim.is_symlink(), "a link to foreign content was kept as if it were the shim")
        self.assertIn("package", (shim / "commit_guardian.json").read_text(encoding="utf-8"))

    def test_a_copy_strategy_without_the_maker_request_still_replaces_links(self):
        # covers: BO-4300b-4-ii
        # angle: seam
        # must_catch: keeping links whenever the strategy is copy, overriding a project that chose copies
        """A project that itself chose copies (no maker request) gets copies, exactly as before."""
        target = _project(self.tmp)
        env = {"LEAFCUTTER_SHIM_STRATEGY": "copy"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("LEAFCUTTER_SHIM_KEEP_LINKS", None)
            _build_shims(target)
        self.assertFalse((target / SHIM).is_symlink(), "a chosen copy strategy was overridden")

    def test_the_maker_asks_its_install_build_to_copy_and_keep_committed_links(self):
        # covers: BO-4300b-4-ii
        # angle: seam
        # must_catch: the maker sets the copy strategy but never asks the build to keep committed links
        """The maker's install command runs with both requests in its environment, declared command or not."""
        ws = self.tmp / "ws"
        (ws / ".claude").mkdir(parents=True)
        (ws / "dump_env.py").write_text(
            "import json, os, pathlib\n"
            "keys = ('LEAFCUTTER_SHIM_STRATEGY', 'LEAFCUTTER_SHIM_KEEP_LINKS')\n"
            "pathlib.Path(__file__).with_name('env.json').write_text(json.dumps({k: os.environ.get(k) for k in keys}))\n",
            encoding="utf-8")
        config = ws / ".claude" / "skills_config.json"
        config.write_text(json.dumps({"workspace_install_command": ["{python}", "dump_env.py"]}), encoding="utf-8")
        result = wr.run_install_build(ws, config, None)
        self.assertTrue(result["ok"], result)
        seen = json.loads((ws / "env.json").read_text(encoding="utf-8"))
        self.assertEqual(seen, {"LEAFCUTTER_SHIM_STRATEGY": "copy", "LEAFCUTTER_SHIM_KEEP_LINKS": "1"})


if __name__ == "__main__":
    unittest.main()
