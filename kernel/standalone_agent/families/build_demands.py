"""
MODULE: kernel.standalone_agent.families.build_demands
GOAL: Say which files a requirement asks for that no author of a build run may write, and the
    way out of each; say which declared files its producer may write.
BUSINESS CONTEXT: DK-900d-1-vi and DK-900b-1-xvii. Two build runs stopped after paid model calls:
    the test design asked for an __init__.py and a conftest.py, which the test writer may not
    write, and a new code file lay in a folder ending in _tests, which the coder may not touch.
    DK-900d-1-xii: a third run was planned with a .md and a .json for python-coder.
ARCHITECTURE: Asked by planning (planning.records, planning.design) and by the start of a build
    run (kernel.graphs.build_run.preflight). The rule itself stays in build_paths, where
    build_checks applies it to the proposals; nothing here restates it. may_write is the one
    rule for the files a producer may be given, held by planning and by the start of a build.
    A support file in a test folder that exists is not named: a person may add it before the
    build. The wording of a design is read for the
    usual forms only ("beside it a conftest.py", "a new _helper.py", "folder x/: _helper.py");
    a demand worded otherwise is refused at the proposal, as before.
"""

# criterion: DK-900d-1-vi
# criterion: DK-900b-1-xvii
# criterion: DK-900d-1-xii
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path, PurePosixPath
import re
from typing import Any

from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.build_paths import (
    is_new_test_file, is_permitted, is_test_path,
)

_SUPPORT = r"(?:[\w.\-]+/)*(?:__init__|conftest|_\w+)\.py"
_SUPPORT_FILE = re.compile(_SUPPORT)
#: A support file named as one to be made, and the further ones of the same list.
_ASKED_FOR = re.compile(
    r"(?:\bnew(?:\s+(?:files?|helpers?|modules?))?|\bbeside\s+(?:it|them)|\bfolder\s+[\w./\-]+/:)"
    rf",?\s+(?:an?\s+)?({_SUPPORT}(?:(?:,\s*and|,|\s+and)\s+(?:an?\s+)?{_SUPPORT})*)",
    re.IGNORECASE)


def may_write(workspace: Path, agent: str, path: str) -> bool:
    """True when the producer may be given the file: its kind, plainly written, unprotected.

    The one rule for the declared files of a requirement that a coder builds.
    """
    return path.endswith(tuple(profiles.PRODUCERS[agent]["suffixes"])) \
        and is_permitted(workspace, path)


def _not_given(agent: str, path: str) -> str:
    """Why the producer may not be given the file, and what to do instead."""
    suffixes = tuple(profiles.PRODUCERS[agent]["suffixes"])
    if path.endswith(suffixes):
        return (f"{agent} may not write a protected or not plainly written path; take it out of "
                "declared_files")
    why = f"{agent} writes {'/'.join(suffixes)} files only; take it out of declared_files"
    if path.endswith(".md"):
        return (f"{why}: a documentation page belongs in a requirement of its own, for a page "
                "author, or is written after the build")
    if path.endswith(".json"):
        return f"{why}: a person enters it by hand before the build"
    return (f"{why}: give it a requirement of its own, or have a person make the change before "
            "the build")


def _probes(folder: str) -> tuple[str, str]:
    """The names a new test in the folder could have, one per test framework."""
    return f"{folder}/test_x.py", f"{folder}/x.test.ts"


def _writable(path: str) -> bool:
    """True when the coder (no test) or the test writer (a new test file) may write the path."""
    folder = PurePosixPath(path).parent.as_posix()
    return not is_test_path(path) or is_new_test_file(path, (f"{folder}/",))


def _way_out(path: str) -> str:
    """Why nobody may write the path, and what to do instead."""
    folder = PurePosixPath(path).parent.as_posix()
    if any(is_new_test_file(probe, ()) for probe in _probes(folder)):
        return ("the test writer may only write new test files (test_*.py, or *.test.ts(x) in a "
                "web project) and the coder writes nothing in a test folder; put its content "
                "into the test file, or have a person add the file before the build")
    if is_test_path(f"{folder}/x.py"):
        return (f"the folder {folder}/ counts as a test folder because of its name, so the coder "
                "may not write there; choose a folder whose name does not mark it as one for "
                "tests (none ending in _tests)")
    return ("its name marks it as part of the tests, so the coder may not write it; choose "
            "another file name")


def _builds_with_tests(record: Mapping[str, Any]) -> bool:
    """True for a requirement the test writer and a coder build together."""
    entry = profiles.producer_of(record.get("assigned_agent"))
    return entry is not None and entry["proof"] == "tests"


def _grouped(found: list[tuple[str, str, str]]) -> list[str]:
    """One message per way out, naming its files, from (path, where, way out) entries."""
    files: dict[str, dict[str, str]] = {}
    for path, where, way_out in found:
        files.setdefault(way_out, {}).setdefault(path, f"{path} ({where})")
    return [f"{', '.join(named.values())}: {way_out}" for way_out, named in files.items()]


def _faults(workspace: Path, places: list[tuple[str, str]]) -> list[str]:
    """The missing files nobody may write, each once, in one message per way out."""
    return _grouped([
        (path, where, _way_out(path)) for path, where in places
        if path and not (workspace / path).exists() and not _writable(path)])


def _declared(record: Mapping[str, Any]) -> list[str]:
    """The paths of the declared files."""
    return [str(item.get("path") if isinstance(item, dict) else item)
            for item in record.get("declared_files") or []]


def declared_faults(workspace: Path, record: Mapping[str, Any]) -> list[str]:
    """The declared files of a requirement that no author of its build may write.

    A file its producer may not be given is named whether it exists or not (may_write, which
    the start of a build holds too); of the others, a new one neither author may write.

    Args:
        workspace: The project the requirement belongs to.
        record: The requirement record.

    Returns:
        list[str]: One message per way out, naming its files; empty when all can be written.
    """
    if not _builds_with_tests(record):
        return []
    agent = record["assigned_agent"]
    declared = _declared(record)
    refused = [path for path in declared if not may_write(workspace, agent, path)]
    return [
        *_grouped([(path, "declared files", _not_given(agent, path)) for path in refused]),
        *_faults(workspace, [(path, "declared files")
                             for path in declared if path not in refused])]


def _asked_for(entry: dict[str, Any], folder: str, declared: set[str]) -> list[str]:
    """The support files the description of one designed test asks to be made.

    A bare name lies beside the test, unless the requirement declares a file of that name; one
    with a folder may leave out what lies above that folder in the path of the test folder.
    """
    parts = folder.split("/")
    asked = []
    for listed in _ASKED_FOR.findall(str(entry.get("description") or "")):
        for name in _SUPPORT_FILE.findall(listed):
            first = name.split("/")[0]
            if first == name:
                if name == "__init__.py" or name not in declared:
                    asked.append(f"{folder}/{name}")
            else:
                above = parts[:parts.index(first)] if first in parts else []
                asked.append("/".join([*above, name]))
    return asked


def _holds_declared_test(workspace: Path, folder: str, declared: set[str]) -> bool:
    """True when a declared test that exists lies in the folder: the test writer may change it."""
    return any(path.startswith(f"{folder}/") and is_test_path(path)
               and (workspace / path).is_file() for path in declared)


def design_faults(workspace: Path, record: Mapping[str, Any]) -> list[str]:
    """What the test design of a requirement asks for that no author may write.

    A declared file is left to declared_faults: the test designer cannot change that list.

    Args:
        workspace: The project the requirement belongs to.
        record: The requirement record.

    Returns:
        list[str]: One message per test folder and per way out; empty when it can be built.
    """
    if not _builds_with_tests(record):
        return []
    entries = [entry for entry in record.get("test_spec") or [] if isinstance(entry, dict)]
    python = ".py" in profiles.PRODUCERS[record["assigned_agent"]]["suffixes"]
    declared = set(_declared(record))
    names = {PurePosixPath(path).name for path in declared}
    folders: dict[str, str] = {}
    places: list[tuple[str, str]] = []
    for entry in entries:
        where = f"test design, {entry.get('name')}"
        folder = str(entry.get("target_dir") or "").strip("/")
        places.append((str(entry.get("code_file") or ""), where))
        if not python or not folder:
            continue
        if not (is_new_test_file(_probes(folder)[0], (f"{folder}/",))
                or _holds_declared_test(workspace, folder, declared)):
            folders.setdefault(folder, (
                f"{folder}/ ({where}): no new test_*.py file may be written there; name a folder "
                "below tests/, test/ or unit_tests/ as target_dir"))
        places += [(path, where) for path in _asked_for(entry, folder, names)]
    return [*folders.values(), *_faults(
        workspace, [place for place in places if place[0] not in declared])]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New module. (#DK-900d-1-vi) (#DK-900b-1-xvii)
# - 2027-01-01 [python-coder]: may_write, moved here from the start check; a declared file the
#   producer may not be given is refused at planning, existing ones too. (#DK-900d-1-xii)
# ====================================================================
