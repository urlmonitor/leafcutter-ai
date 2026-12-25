"""
MODULE: kernel.observability.deny_globs
GOAL: Decide whether a repository path is covered by one of the deny globs.
BUSINESS CONTEXT: One matcher for the files that may not leave the process. The redactor uses
    it for export; the standalone planning roles use it before they open a file a stored
    record names (DK-700a-5-x), in an install that ships no kernel configuration module.
ARCHITECTURE: Pure and dependency-free, so it ships alone. redaction re-exports it.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Iterable


def matches_deny_glob(path: str, deny_globs: Iterable[str]) -> bool:
    """Return True if a path (an optional #fragment is ignored) matches a repo deny glob."""
    normal = path.split("#", 1)[0].replace("\\", "/").removeprefix("./")
    base = normal.rsplit("/", 1)[-1]
    for glob in deny_globs:
        if fnmatch.fnmatchcase(normal, glob):
            return True
        if glob.startswith("**/") and fnmatch.fnmatchcase(normal, glob[3:]):
            return True
        if "/" not in glob and fnmatch.fnmatchcase(base, glob):
            return True
    return False


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: Moved out of redaction unchanged so it can ship without
#   the kernel configuration. (#DK-700a-5-x)
# ====================================================================
