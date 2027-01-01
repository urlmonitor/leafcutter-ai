"""
MODULE: prepass_search.found_tests
GOAL: Find the existing tests of a requirement's declared files, with the helpers they use.
BUSINESS CONTEXT: DK-900d-1-x. A planning run put every planned test into a folder whose helpers
    could not drive the changed code, because the folders were guessed from folder names.
ARCHITECTURE: Part of the design pre-pass (design_prepass.py), which the design grounding rule
    asks as well, so both name the same folders. A test is a file matching the project's test
    file pattern; hidden, installed and nested-checkout folders are not walked. Sizes are taken
    from the text with LF line ends and every tie ends in the path, so checkouts agree.

DECISION HISTORY:
  - 2026-12-31 [python-coder/DK-900d-1-x]: New module, a folder of its own because
    scripts/ac_store is full.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
import os
from pathlib import Path, PurePosixPath
import re
import sys

MAX_TESTS, MAX_HELPERS = 4, 4
_SKIPPED_DIRS = frozenset({"node_modules", "__pycache__", "site-packages", "venv"})
_TEST_FOLDERS = frozenset({"test", "tests", "unit_tests"})
_CODE_SUFFIXES = frozenset({".py", ".js", ".ts", ".tsx", ".jsx", ".sql", ".sh", ".ps1"})
#: Names too many files use: they count only with their package or path.
_COMMON_WORDS = frozenset({
    "__init__", "__main__", "answer", "case", "common", "config", "family", "gate_steps", "graph",
    "index", "main", "models", "runtime", "state", "steps", "store", "utils"})
_IMPORT = re.compile(
    r"^[ \t]*(?:from[ \t]+([.\w]+)[ \t]+import[ \t]+(\([^)]*\)|[^\n#;]+)|import[ \t]+([\w.]+))", re.M)


def _walk(repo_root: Path, pattern: str) -> tuple[list[str], set[str]]:
    """The project's test files, sorted, and all its Python files; hidden, installed and nested
    checkout folders are left out."""
    tests: list[str] = []
    python: set[str] = set()
    root = str(repo_root)
    for folder, names, files in os.walk(root):
        names[:] = [n for n in names if not n.startswith(".") and n not in _SKIPPED_DIRS
                    and not any(os.path.exists(os.path.join(folder, n, mark)) for mark in (".git", "pyvenv.cfg"))]
        prefix = os.path.relpath(folder, root).replace(os.sep, "/")
        prefix = "" if prefix == "." else prefix + "/"
        tests += [prefix + f for f in files if fnmatchcase(f, pattern)]
        python.update(prefix + f for f in files if f.endswith(".py"))
    return sorted(tests), python


def _imports(text: str) -> list[str]:
    """Every dotted name the import lines of `text` name, leading dots kept."""
    names: list[str] = []
    for source, members, plain in _IMPORT.findall(text):
        if plain:
            names.append(plain)
            continue
        names.append(source)
        joint = "" if source.endswith(".") else "."
        names += [source + joint + part.split()[0]
                  for part in members.strip("()\n ").split(",") if part.split()]
    return names


def _module_file(python: set[str], folder: str, name: str) -> str | None:
    """The project file a dotted import of a test in `folder` means, or None."""
    rest = name.lstrip(".")
    dots = len(name) - len(rest)
    if not rest:
        return None
    here = folder.split("/") if folder else []
    tail = rest.replace(".", "/") + ".py"
    bases = [here[:len(here) - dots + 1]] if dots else [[], here]
    for base in bases if dots - 1 <= len(here) else []:
        path = "/".join([*base, tail])
        if path in python:
            return path
    return None


class TestIndex:
    """The project's test files with their texts and helpers, read once per report."""

    __test__ = False

    def __init__(self, repo_root: Path, pattern: str) -> None:
        self.root, self.pattern = repo_root, pattern
        self.texts: dict[str, str] = {}
        self.imports: dict[str, list[str]] = {}
        self.helpers: dict[str, list[str]] = {}
        self.tests, self.python = _walk(repo_root, pattern)

    def read(self, path: str) -> str:
        """The text of a file with LF line ends; an unreadable one reads as empty."""
        if path not in self.texts:
            try:
                self.texts[path] = (self.root / path).read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                print(f"design_prepass: not searched: {path}: {exc}", file=sys.stderr)
                self.texts[path] = ""
        return self.texts[path]

    def imported(self, path: str) -> list[str]:
        """The names `path` imports."""
        if path not in self.imports:
            self.imports[path] = _imports(self.read(path))
        return self.imports[path]

    def helpers_of(self, test: str) -> list[str]:
        """The shared files a test uses: its folder's conftest and what it imports from the tests."""
        if test not in self.helpers:
            folder = test.rpartition("/")[0]
            conftest = f"{folder}/conftest.py" if folder else "conftest.py"
            found = {conftest} if conftest in self.python else set()
            for name in self.imported(test) if test.endswith(".py") else []:
                path = _module_file(self.python, folder, name)
                if path and _TEST_FOLDERS & set(PurePosixPath(path).parts[:-1]) \
                        and PurePosixPath(path).name != "__init__.py" \
                        and not fnmatchcase(PurePosixPath(path).name, self.pattern):
                    found.add(path)
            self.helpers[test] = sorted(found)
        return self.helpers[test]


class _Sought:
    """How a text names one declared file: 3 the module, 2 its package, 1 only a word, 0 nothing."""

    def __init__(self, path: str) -> None:
        pure = PurePosixPath(path)
        parts = pure.with_suffix("").parts
        if pure.stem == "__init__":
            parts = parts[:-1] or parts
        self.code = pure.suffix.lower() in _CODE_SUFFIXES
        self.path = pure.as_posix()
        self.stem = parts[-1]
        self.plain = self.stem not in _COMMON_WORDS
        python = pure.suffix == ".py" and len(parts) > 1
        self.module = ".".join(parts) if python else ""
        parent = pure.parent.parts
        self.packages = [".".join(parent), "/".join(parent) + "/"] if len(parent) > 1 and self.code else []
        self.word = re.compile(rf"(?<![A-Za-z0-9]){re.escape(self.stem)}(?![A-Za-z0-9])")
        self.dotted = re.compile(rf"(?<![\w.]){re.escape(self.module)}(?!\w)") if python else None
        self.needles = [self.stem, self.path, *self.packages]
        self.patterns = [(p, re.compile(rf"(?<![\w./]){re.escape(p)}(?!\w)")) for p in self.packages]
        self.weights: dict[str, int] = {}

    def weight(self, index: TestIndex, path: str) -> int:
        """The strongest way `path` names the declared file, judged once per file."""
        if path not in self.weights:
            self.weights[path] = self._judge(index, path)
        return self.weights[path]

    def _judge(self, index: TestIndex, path: str) -> int:
        text = index.read(path)
        if not any(needle in text for needle in self.needles):
            return 0
        if self._names_it(text, index.imported(path) if path.endswith(".py") else []):
            return 3 if self.code else 1
        if any(package in text and pattern.search(text) for package, pattern in self.patterns):
            return 2
        return 1 if self.plain and self.stem in text and self.word.search(text) else 0

    def _names_it(self, text: str, imports: list[str]) -> bool:
        """True when the text imports or names the declared file itself."""
        if self.path in text:
            return True
        if self.dotted and (self.module in imports or (self.module in text and self.dotted.search(text))):
            return True
        if not (self.plain and self.code):
            return False
        return f"{self.stem}.py" in text or any(name.split(".")[-1] == self.stem for name in imports)


def _folder_counts(tier: list[dict], files: int, floor: int) -> tuple[dict[str, list[dict]], dict[str, list[int]]]:
    """Per folder its own hits, and per declared file how many tests of the folder reach it.

    A folder counts its own tests and those elsewhere that use one of its helpers.
    """
    folders: dict[str, list[dict]] = {}
    for hit in tier:
        folders.setdefault(PurePosixPath(hit["path"]).parent.as_posix(), []).append(hit)
    members = {f: {h["path"]: h["weights"] for h in group} for f, group in folders.items()}
    for hit in tier:
        for helper in hit["helpers"]:
            folder = PurePosixPath(helper).parent.as_posix()
            if folder in members:
                members[folder][hit["path"]] = hit["weights"]
    counts = {f: [sum(w[i] >= floor for w in found.values()) for i in range(files)]
              for f, found in members.items()}
    return folders, counts


def _choose(hits: list[dict], files: int) -> list[dict]:
    """Up to MAX_TESTS hits, strong before weak, one per folder in turn.

    The next folder is the one with the most tests of the files no chosen test reaches yet.
    """
    chosen: list[dict] = []
    covered: set[int] = set()
    for strong, floor in ((True, 2), (False, 1)):
        tier = sorted((h for h in hits if h["strong"] is strong), key=lambda h: h["rank"])
        folders, counts = _folder_counts(tier, files, floor)
        turn: set[str] = set()
        while folders and len(chosen) < MAX_TESTS:
            turn = turn or set(folders)
            best = min(turn, key=lambda f: (
                -sum(n for i, n in enumerate(counts[f]) if i not in covered), -sum(counts[f]), f))
            turn.discard(best)
            chosen.append(folders[best].pop(0))
            covered |= {i for i, w in enumerate(chosen[-1]["weights"]) if w >= floor}
            if not folders[best]:
                del folders[best]
    return chosen


def existing_tests(index: TestIndex, declared: list[str]) -> tuple[list[dict], int]:
    """The best MAX_TESTS tests of the declared files with their helpers, and how many more there are.

    A test that imports or names a module (itself or through a helper) comes before one that
    only mentions a word. Folders take turns (see _choose).
    """
    paths = sorted({path.replace("\\", "/") for path in declared})
    sought = [_Sought(p) for p in paths if not fnmatchcase(PurePosixPath(p).name, index.pattern)]
    hits = []
    for test in index.tests:
        if test in paths:
            continue
        own = [s.weight(index, test) for s in sought]
        shared = {h: [s.weight(index, h) for s in sought] for h in index.helpers_of(test)}
        total = [max(column) for column in zip(own, *shared.values())]
        if any(total):
            hits.append({"path": test, "weights": total, "strong": max(total) > 1, "helpers": shared,
                         "rank": (-sum(total), -sum(own), len(index.read(test)), test)})
    chosen = _choose(hits, len(sought))
    listed = []
    for hit in chosen:
        helpers = sorted(hit["helpers"], key=lambda h: (-sum(hit["helpers"][h]), h))
        listed.append({"path": hit["path"], "helpers": helpers[:MAX_HELPERS],
                       "helpers_not_listed": len(helpers[MAX_HELPERS:])})
    return listed, len(hits) - len(listed)
