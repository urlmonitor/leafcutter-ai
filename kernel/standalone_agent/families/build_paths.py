"""
MODULE: kernel.standalone_agent.families.build_paths
GOAL: The path rules of the build specialists: which spelling is acceptable at all, what
    counts as a test file and which locations are never writable.
BUSINESS CONTEXT: DK-700a-5-xi. No wording of a path may reach a test or a protected file:
    an alias (trailing dot or space, short name, link, control character) is refused.
    BO-3500e-2: vitest files and everything below __tests__ are tests too.
ARCHITECTURE: The string rules are pure; resolves_as_written() asks the file system which
    file a path really names. Used at admission and again on every proposed destination.
"""

# criterion: BO-3500e-2
from __future__ import annotations

from pathlib import Path, PurePosixPath
import unicodedata

_TEST_FOLDERS = frozenset({"tests", "unit_tests", "test"})
_WEB_TEST_FOLDER = "__tests__"
#: The file names a web project's vitest runs; .spec files are tests, but none is proposed.
_WEB_TESTS = (".test.ts", ".test.tsx")
_WEB_SPECS = (".spec.ts", ".spec.tsx")
#: What steers a web project's tests, as conftest.py does for pytest.
_WEB_MOCK_FOLDER = "__mocks__"
_WEB_SETUPS = ("vitest.setup.", "vitest.config.", "vitest.workspace.", "vite.config.")
_PROTECTED_ROOTS = ("docs/acceptance-criteria", "docs/product-truth")
_PROTECTED_PARTS = frozenset({".leafcutter", ".git"})
_UNSAFE_CHARACTERS = frozenset('\\:<>"|?*')
_MAX_PART = 255
#: Names Windows treats as a device whatever their case or extension. Refused everywhere, so a
#: proposal made on one platform can be applied on any other.
_DEVICE_NAMES = frozenset(
    {"con", "prn", "aux", "nul", "conin$", "conout$"}
    | {f"{port}{number}" for port in ("com", "lpt") for number in "0123456789\u00b9\u00b2\u00b3"})


def _is_plain_part(part: str) -> bool:
    """True for one path part every file system reads back as written."""
    if part in ("", ".", "..") or part[-1] in ". " or len(part.encode()) > _MAX_PART:
        return False
    return part.partition(".")[0].rstrip().casefold() not in _DEVICE_NAMES


def is_plain_relative(path: str) -> bool:
    """True for a normalised, workspace-relative POSIX path with no alias or escape in it."""
    if any(c in _UNSAFE_CHARACTERS or unicodedata.category(c).startswith("C") for c in path):
        return False
    return all(_is_plain_part(part) for part in path.split("/"))


def resolves_as_written(root: Path, relative: str) -> bool:
    """True when ``relative`` names, below the resolved ``root``, exactly the file it spells.

    A link, junction or short name anywhere on the way resolves to another spelling and is
    therefore refused. Letter case is ignored.
    """
    try:
        actual = (root / relative).resolve().relative_to(root).as_posix()
    except (OSError, ValueError, RuntimeError):
        return False
    return actual.casefold() == relative.casefold()


def is_protected(path: str) -> bool:
    """True for a path inside a canonical store, an install or git's own folder."""
    lowered = path.casefold()
    return bool(_PROTECTED_PARTS & set(lowered.split("/"))) or any(
        lowered == root or lowered.startswith(root + "/") for root in _PROTECTED_ROOTS)


def is_permitted(root: Path, relative: str) -> bool:
    """True for a plainly written, unprotected path that names exactly what it spells."""
    return (is_plain_relative(relative) and not is_protected(relative)
            and resolves_as_written(root, relative))


def is_test_path(path: str) -> bool:
    """True for anything that belongs to the test suite (the coder may not touch it)."""
    pure = PurePosixPath(path.casefold())
    name = pure.name
    folders = pure.parts[:-1]
    if _TEST_FOLDERS & set(folders) or any(folder.endswith("_tests") for folder in folders):
        return True
    if {_WEB_TEST_FOLDER, _WEB_MOCK_FOLDER} & set(folders) or name.startswith(_WEB_SETUPS):
        return True
    if name.endswith((*_WEB_TESTS, *_WEB_SPECS)):
        return True
    return (name in ("conftest.py", "tests.py") or name.startswith("test_")
            or name.endswith("_test.py"))


def is_new_test_file(path: str, designed_folders: tuple[str, ...]) -> bool:
    """True for a new test inside the designed folders, or in a test folder if none is designed.

    A test_*.py file must lie in a test folder in any case; a *.test.ts(x) file may also lie in
    a designed folder of another name.
    """
    pure = PurePosixPath(path)
    folders = set(pure.parts[:-1])
    designed = any(path.startswith(folder) for folder in designed_folders)
    if pure.name.endswith(_WEB_TESTS) and not pure.name.startswith("."):
        return designed or (not designed_folders and _WEB_TEST_FOLDER in folders)
    if not (pure.name.startswith("test_") and pure.suffix == ".py"):
        return False
    return bool(_TEST_FOLDERS & folders) and (designed or not designed_folders)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 14:00 [python-coder]: New module. (#DK-700a-5-xi)
# - 2026-12-24 18:00 [python-coder]: A path must be plainly written and resolve to exactly
#   that spelling, so no alias reaches a test or protected file. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: Windows device names are refused on every platform;
#   tests.py and *_tests folders belong to the test suite. (#DK-700a-5-xi)
# - 2026-12-30 [python-coder]: vitest file names and the __tests__ folder. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: vitest's set-up files and __mocks__ too. (#BO-3500e-2)
# ====================================================================
