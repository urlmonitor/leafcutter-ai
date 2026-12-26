"""
MODULE: scripts/build_orchestration/_wvr_paths.py
GOAL: The path rules of the wrong-version runs: which repo-relative files are tests (no wrong
    version may touch them, the fix undone leaves them alone, the sweep watches them) and
    which raw paths are refused as outside the repository or inside its version-control folder.
BUSINESS CONTEXT: TQ-500g-1-i / -ix / -x and TQ-500g-3-i. Moved out of ``_wvr_scope`` unchanged
    (TQ-500g-1-xix), except that a ``.spec.tsx`` file now counts as a test: vitest collects
    ``*.spec.tsx`` (the DIAGraph site does), and before this a ``Widget.spec.tsx`` outside a test
    folder read as source, so a wrong version could alter it, the fix undone could revert it and
    the sweep did not watch edits to it.
ARCHITECTURE: Pure functions plus one filesystem resolve in :func:`path_refusal`. ``_wvr_scope``
    re-exports every name, so ``from _wvr_scope import is_test_path`` keeps working.
"""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

_TEST_DIR_NAMES = frozenset({"tests", "unit_tests", "test", "__tests__"})
_TEST_SUFFIXES = (".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")
_FOLDER_WORDS = re.compile(r"[-_.\s]+")
OUTSIDE = "outside the repository"
VCS_FOLDER = "inside the version-control folder"


def _in_test_folder(folders: list[str]) -> bool:
    """Whether one of *folders* (case-folded) has the word ``test`` or ``tests`` in its name, or there is none."""
    return not folders or any({"test", "tests"}.intersection(_FOLDER_WORDS.split(f)) for f in folders)


def is_test_path(rel: str, test_root_rel: str | None) -> bool:
    """Return whether *rel* (repo-relative POSIX) is a test file no wrong version may touch.

    Compared case-insensitively, because the worktree may sit on a case-insensitive filesystem.
    A name such as ``test_x.py`` or ``x_test.py`` counts only together with a test folder (or at the top of
    the repo): ``scripts/ac_store/test_enforcement.py`` is a production module (TQ-500g-3-viii).
    """
    folded = rel.casefold()
    parts = folded.split("/")
    name = parts[-1]
    if test_root_rel:
        prefix = test_root_rel.casefold().rstrip("/")
        if folded == prefix or folded.startswith(prefix + "/"):
            return True
    return (
        bool(_TEST_DIR_NAMES.intersection(parts[:-1]))
        or name.endswith(_TEST_SUFFIXES)
        or name == "conftest.py"
        or ((name.startswith("test_") or name.endswith("_test.py")) and _in_test_folder(parts[:-1]))
    )


def path_refusal(root: Path, raw: str) -> str | None:
    """Return why *raw* is not a repo-relative path inside *root* (``OUTSIDE``/``VCS_FOLDER``), else ``None``.

    Refuses a drive or anchor, a leading slash or backslash, ``..``, any ``.git`` component
    (case-insensitive) and anything whose resolved path leaves *root* (symlinks, junctions).
    """
    if not raw or raw[0] in "/\\":
        return OUTSIDE
    pure = PureWindowsPath(raw)
    if pure.drive or pure.anchor or ".." in pure.parts:
        return OUTSIDE
    if any(p.casefold() == ".git" for p in pure.parts):
        return VCS_FOLDER
    try:
        (root / pure.as_posix()).resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return OUTSIDE
    return None


def safe_rel(root: Path, raw: str) -> str | None:
    """Return *raw* as a repo-relative POSIX path inside *root*, else ``None`` (see :func:`path_refusal`)."""
    return None if path_refusal(root, raw) else PureWindowsPath(raw).as_posix()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-09 [python-coder/TQ-500g-1-xix]: Moved is_test_path,
#   path_refusal and _safe_rel here from _wvr_scope (which re-exports them)
#   so _wvr_scope, already over the size limit, could take the vitest scope
#   change; .spec.tsx joined the test suffixes.
# - 2026-12-24 [quick-fix/TQ-500g-3-viii]: A test_* or *_test.py name counts
#   only in a test folder or at the top of the repo.
# ====================================================================
