"""
MODULE: kernel.graphs.build_run.file_choice.snapshot
GOAL: The files of a repository at one commit: which may be read and proposed, their words and
    who imports whom.
BUSINESS CONTEXT: DK-900b-6-i. The search must see the commit it is asked about, not whatever
    lies in the working tree, and must give the same answer each time.
ARCHITECTURE: git ls-tree and one long-lived git cat-file --batch (git_read.py); no working-
    tree read, no network. What was read from a blob is kept by its sha, so a replay over many
    commits reads each blob once.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path, PurePosixPath
import posixpath
import re
import sys
from typing import NamedTuple

from kernel.graphs.build_run.file_choice.git_read import (
    BlobReader,
    commit_of,
    run_git,
    top_folder,
)

MAX_BYTES = 400_000
SUFFIXES = frozenset({".py", ".js", ".ts", ".tsx", ".cjs", ".mjs", ".md", ".json", ".yml",
                      ".yaml", ".ini", ".toml", ".sh", ".ps1", ".css", ".jsonl", ""})
JS_SUFFIXES = frozenset({".js", ".ts", ".tsx", ".cjs", ".mjs"})
RECORD_DIR = "docs/acceptance-criteria/"

_SKIPPED = ("docs/analysis/", "reports/", "debugging/", ".leafcutter/", ".claude/", "docs/retros")
_TEST_DIRS = frozenset({"unit_tests", "tests", "test-logs", "__tests__"})
#: Only at the top of the repository: kernel/memory/ is code.
_NEVER_PREFIXES = (RECORD_DIR, "changelogs/", "docs/product-truth/", "docs/INDEX", "tickets/",
                   "docs/known", "memory/")
_NEVER_NAMES = frozenset({"INDEX.md", "index.json", "index.yaml"})

_STOP = frozenset(
    "the and for with that this its are was not when then given which one only same every each "
    "any all has have had never must may can than into out but they them their there who what "
    "will would does did done been being after before while still also own other more most such "
    "per via where without under over test tests unit pytest real".split())
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*")
_PART = re.compile(r"[_-]+")
# The limits and the + after a repeat (never give back) keep hostile lines from costing
# quadratic time. A bracketed list over the limit still tells its module.
_PY_FROM = re.compile(
    r"^[ \t]*+from[ \t]++(\.{0,20}+)([\w.]{0,300}+)[ \t]++import[ \t]++"
    r"(\([^)]{0,8000}+\)|[^\n]{0,8000})", re.M)
_PY_IMPORT = re.compile(r"^[ \t]*+import[ \t]++([^\n#]{1,1000})", re.M)
_JS_IMPORT = re.compile(
    r"""(?:from|import|require)\s{0,20}+\(?\s{0,20}+['"](\.[^'"\n]{0,300}+)['"]""")
_JS_ENDINGS = ("", ".ts", ".tsx", ".js", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js")


class Import(NamedTuple):
    """One import as written: leading dots, module (a path for JavaScript), imported names."""

    dots: int
    module: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class Document:
    """What the search keeps of one blob."""

    words: Counter[str]
    length: int
    imports: tuple[Import, ...]


BlobCache = dict[tuple[str, str], Document]


def is_candidate(path: str, size: int) -> bool:
    """Whether the search reads this file at all."""
    return (size < MAX_BYTES and PurePosixPath(path).suffix.lower() in SUFFIXES
            and not path.startswith(_SKIPPED))


def is_test_side(path: str) -> bool:
    """Whether the file lies in one of the test folders."""
    return bool(_TEST_DIRS.intersection(path.split("/")[:-1]))


def is_proposable(path: str) -> bool:
    """Whether the file may be proposed: no test, record, changelog or generated index."""
    *folders, name = path.split("/")
    if _TEST_DIRS.intersection(folders) or path.startswith(_NEVER_PREFIXES):
        return False
    return not (name in _NEVER_NAMES or "/test_" in f"/{path}"
                or name.endswith((".test.ts", ".test.tsx")))


def words_of(text: str) -> Counter[str]:
    """Count the lower-case words; a name with _ or - also gives its parts."""
    counts: Counter[str] = Counter()
    for word, times in Counter(_WORD.findall(text.lower())).items():
        parts = _PART.split(word) if "_" in word or "-" in word else ()
        for name in (word, *parts):
            if len(name) > 2 and name not in _STOP:
                counts[sys.intern(name)] += times
    return counts


@lru_cache(maxsize=None)
def path_words(path: str) -> frozenset[str]:
    """The words of a file's path."""
    return frozenset(words_of(path))


def _names(listed: str) -> tuple[str, ...]:
    """The imported names of a from-import, without comments, brackets and aliases."""
    bare = re.sub(r"#[^\n]*", "", listed).strip("() \t\r\n\\")
    return tuple(part.split()[0] for part in bare.split(",") if part.split())


def _imports(suffix: str, text: str) -> Iterator[Import]:
    """The imports of a Python or JavaScript text, as written."""
    if suffix == ".py":
        for dots, module, listed in _PY_FROM.findall(text):
            yield Import(len(dots), module, _names(listed))
        for listed in _PY_IMPORT.findall(text):
            yield from (Import(0, name, ()) for name in _names(listed))
    elif suffix in JS_SUFFIXES:
        yield from (Import(0, target, ()) for target in _JS_IMPORT.findall(text))


def _dotted(path: str) -> str:
    """The module name of a Python file seen from the top of the repository."""
    return path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


class _Modules:
    """Finds the file an import means."""

    def __init__(self, paths: list[str]) -> None:
        """Index the Python files by module name, full and by every shorter ending."""
        self._paths = frozenset(paths)
        self._full: dict[str, str] = {}
        self._endings: dict[str, list[str]] = defaultdict(list)
        for path in paths:
            if path.endswith(".py"):
                name = _dotted(path)
                self._full.setdefault(name, path)
                parts = name.split(".")
                for start in range(len(parts)):
                    self._endings[".".join(parts[start:])].append(path)

    def targets(self, path: str, suffix: str, wanted: Import) -> Iterable[str]:
        """The tracked files one import of the file at path means."""
        if suffix != ".py":
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), wanted.module))
            return [base + end for end in _JS_ENDINGS if base + end in self._paths][:1]
        module = wanted.module
        if wanted.dots:
            package = path.split("/")[:-1]
            kept = package[:max(0, len(package) - wanted.dots + 1)]
            module = ".".join([*kept, *filter(None, [module])])
        asked = [module, *(f"{module}.{name}" for name in wanted.names)]
        return [hit for name in asked for hit in self._named(path, name, wanted.dots > 0)]

    def _named(self, path: str, module: str, exact: bool) -> list[str]:
        """The files of a module name; scripts import neighbours without naming the folder."""
        if module in self._full:
            return [self._full[module]]
        hits = [] if exact else self._endings.get(module, [])
        if len(hits) > 1:
            folder = posixpath.dirname(path)
            beside = [hit for hit in hits if posixpath.dirname(hit) == folder]
            hits = beside or (hits if len(hits) == 2 else [])
        return hits


@dataclass
class Snapshot:
    """The tracked files at one commit; documents holds the files the search reads."""

    top: str
    commit: str
    reader: BlobReader
    blobs: dict[str, str]
    documents: dict[str, Document] = field(repr=False)

    @cached_property
    def records(self) -> dict[str, str]:
        """The path of each requirement record by its id."""
        return {PurePosixPath(path).stem: path for path in sorted(self.blobs, reverse=True)
                if path.startswith(RECORD_DIR) and path.endswith(".yaml")}

    @cached_property
    def average_length(self) -> float:
        """The mean number of words of a file."""
        total = sum(document.length for document in self.documents.values())
        return total / max(1, len(self.documents)) or 1.0

    @cached_property
    def importers(self) -> dict[str, set[str]]:
        """For each file the files importing it."""
        modules = _Modules(list(self.documents))
        found: dict[str, set[str]] = defaultdict(set)
        for path, document in self.documents.items():
            suffix = PurePosixPath(path).suffix.lower()
            for wanted in document.imports:
                for target in modules.targets(path, suffix, wanted):
                    if target != path:
                        found[target].add(path)
        return dict(found)

    @cached_property
    def neighbours(self) -> dict[str, set[str]]:
        """For each file the files it imports and the files importing it."""
        linked: dict[str, set[str]] = defaultdict(set)
        for target, sources in self.importers.items():
            for path in sources:
                linked[path].add(target)
                linked[target].add(path)
        return dict(linked)


def _document(reader: BlobReader, sha: str, suffix: str) -> Document:
    """Read one blob and count its words."""
    text = reader.read(sha).decode("utf-8", "replace")
    words = words_of(text)
    return Document(words, sum(words.values()), tuple(_imports(suffix, text)))


def load_snapshot(workspace: Path | str, rev: str, reader: BlobReader,
                  cache: BlobCache | None = None) -> Snapshot:
    """Read the files of one commit; blobs already in the cache are not read again."""
    seen = {} if cache is None else cache
    top = top_folder(workspace)
    commit = commit_of(top, rev)
    blobs: dict[str, str] = {}
    documents: dict[str, Document] = {}
    listing = run_git(top, "ls-tree", "-r", "-l", "-z", commit).split("\0")
    for path, meta in sorted((path, meta.split()) for meta, _, path in
                             (entry.partition("\t") for entry in listing if entry)):
        mode, kind, sha, size = meta
        if kind != "blob" or mode == "120000":
            continue
        blobs[path] = sha
        if is_candidate(path, int(size)):
            key = (sha, PurePosixPath(path).suffix.lower())
            if key not in seen:
                seen[key] = _document(reader, *key)
            documents[path] = seen[key]
    return Snapshot(top, commit, reader, blobs, documents)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: Split from search.py. An import is also found by the ending of
#   the module name, because the scripts import their neighbours that way; folders such as
#   tickets/ and memory/ are left out only at the top of the repository. (#DK-900b-6-i)
# - 2026-12-29 [python-coder]: The package knowledge/ may be proposed; import lines are read
#   in linear time; a subfolder stands for its repository. (#DK-900b-6-i)
# - 2026-12-31 [python-coder]: importers is kept on its own, neighbours is built from it, and
#   is_test_side is public. (#DK-900b-1-xii)
# ====================================================================
