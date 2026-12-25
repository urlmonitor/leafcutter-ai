"""
MODULE: unit_tests/build_orchestration/test_tq500g1xxvii_contents.py
GOAL: One test per confirmed review finding on the copy itself: a leftover whose removal failed
    part-way, a tracked relative link, nested node_modules and a ``.git`` file.

AC: docs/acceptance-criteria/testing-quality/TQ-500-checks-that-can-fail/TQ-500g-1-xxvii.yaml

REAL ARTIFACTS: a real git repo and the real ``_wvr_copy.throwaway`` / ``sweep``. On Windows the
removal is blocked by holding a file open; elsewhere unlink refuses that one file. ``rmtree`` is
replaced by the top-down order of Python 3.11 to 3.13, so the result does not depend on the
interpreter that runs the test.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx
import unit_tests.build_orchestration._tq500g1_fixtures as g1
import unit_tests.build_orchestration._tq500g1xxvii_fixtures as fx

_SCRIPTS = str(g1.REPO_ROOT / "scripts" / "build_orchestration")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import _wvr_copy as copy_mod  # noqa: E402


def _top_down_rmtree(path, ignore_errors=False, onerror=None, *, onexc=None, dir_fd=None):
    """``shutil.rmtree`` as Python 3.11 to 3.13 does it on NTFS: top down, in name order.

    The marker and the lock go before ``tree/`` is entered. (3.14 walks bottom up there.)
    """
    with os.scandir(path) as found:
        entries = sorted(found, key=lambda e: e.name)
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            _top_down_rmtree(entry.path, onexc=onexc)
            continue
        try:
            os.unlink(entry.path)
        except OSError as exc:
            onexc(os.unlink, entry.path, exc)
    os.rmdir(path)


@contextlib.contextmanager
def _held(path: Path, monkeypatch: pytest.MonkeyPatch):
    """Make *path* impossible to remove for the length of the block."""
    if os.name == "nt":
        with path.open("rb"):
            yield
        return
    unlink = os.unlink

    def refuse(target, *a, **kw):
        if os.path.basename(os.fsdecode(target)) == path.name:
            raise PermissionError(13, "held (injected)", os.fsdecode(target))
        unlink(target, *a, **kw)

    with monkeypatch.context() as m:
        m.setattr(os, "unlink", refuse)
        yield


def test_leftover_copy_removed_only_part_way_is_removed_by_a_later_sweep(tmp_path: Path, monkeypatch):
    # covers: TQ-500g-1-xxvii
    # angle: failure
    work, _sha = gitfx.make_worktree(tmp_path, {"held_by_a_process.bin": "x\n"})
    gate = tmp_path / "gate"
    monkeypatch.setattr(shutil, "rmtree", _top_down_rmtree)
    with contextlib.ExitStack() as holding:
        with copy_mod.throwaway(work, gate) as made:
            held = made.tree / "held_by_a_process.bin"
            holding.enter_context(_held(held, monkeypatch))
        folder = made.tree.parent
        assert made.stuck and held.exists(), "the removal did not fail part-way inside tree/"
        copy_mod.sweep(gate)
        assert held.exists() and list((gate / "copies").glob("*.json")), "the held copy is no longer recorded"
    copy_mod.sweep(gate)
    assert not folder.exists(), f"the freed leftover copy was not removed: {sorted(os.listdir(folder))}"
    assert not list((gate / "copies").glob("*.json")), "the record of the removed copy stayed"


def test_tracked_relative_link_leaves_git_status_clean_in_the_copy(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: real_artifact
    work, _sha = gitfx.make_worktree(tmp_path, {"sub/target.txt": "target\n"})
    try:
        os.symlink(os.path.join("sub", "target.txt"), work / "link.txt")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"this OS denies symlink creation: {exc}")
    gitfx.run_git(["config", "core.symlinks", "true"], cwd=work)
    gitfx.commit_all(work, "a tracked relative link")
    assert gitfx.run_git(["ls-files", "-s", "link.txt"], cwd=work).startswith("120000 ")
    assert gitfx.run_git(["status", "--porcelain"], cwd=work) == ""
    with copy_mod.throwaway(work, tmp_path / "gate") as made:
        assert gitfx.run_git(["status", "--porcelain"], cwd=made.tree) == ""
        assert (made.tree / "link.txt").read_text(encoding="utf-8").strip() == "target"
        assert fx.inside(made.tree / "link.txt", made.tree), "the link in the copy leads out of the copy"


def test_nested_node_modules_of_a_vitest_project_are_in_the_copy(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: boundary
    work, _sha = gitfx.make_worktree(tmp_path, {".gitignore": "node_modules/\n", "web/package.json": "{}\n",
                                                "other/package.json": "{}\n"})
    wanted = ["web/node_modules/a/node_modules/b/index.js", "web/node_modules/.pnpm/x/node_modules/x/index.js"]
    for rel in [*wanted, "other/node_modules/y/index.js"]:
        fx.wb(work / rel, "module.exports = 1;\n")
    with copy_mod.throwaway(work, tmp_path / "gate", {"web"}) as made:
        missing = [rel for rel in wanted if not (made.tree / rel).is_file()]
        assert not missing, f"missing in the copy: {missing}"
        assert not (made.tree / "other" / "node_modules").exists(), "a project not in scope was copied"


def test_git_file_inside_an_ignored_folder_is_not_copied(tmp_path: Path):
    # covers: TQ-500g-1-xxvii
    # angle: boundary
    work, _sha = gitfx.make_worktree(tmp_path, {".gitignore": "vendor/\n"})
    fx.wb(work / "vendor" / "lib" / ".git", f"gitdir: {(work / '.git' / 'modules' / 'lib').as_posix()}\n")
    fx.wb(work / "vendor" / "lib" / "code.txt", "code\n")
    with copy_mod.throwaway(work, tmp_path / "gate") as made:
        assert (made.tree / "vendor" / "lib" / "code.txt").is_file(), "the ignored folder was not copied"
        assert not os.path.lexists(made.tree / "vendor" / "lib" / ".git"), "a .git file was copied into the copy"
