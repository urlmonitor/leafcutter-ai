"""
Set-aside location declaration parser and matcher (ADR-070).

Reads a ``set_aside_locations`` value (a list of ``{path, ground}`` objects)
into exactly one of four states and answers, for a repo-relative folder,
whether it lies at or below a declared location. Matching compares whole path
components, never a directory name at any depth and never a string prefix.

The parser takes the configuration section name so a second check (doc-length,
GE-127g) can reuse it; nothing in it is density-specific.

MODULE: _set_aside_locations.py
GOAL: Parse a set-aside declaration into absent / malformed / empty / ok and
    answer folder membership by whole-path-component containment.
BUSINESS CONTEXT: Lets a check set aside a flat, tool-read record store openly
    (with a stated ground) without excusing look-alike folders and without
    failing open when the declaration is lost or broken.
ARCHITECTURE: See docs/architecture/adrs/ADR-070-set-aside-locations-declared-in-configuration.md.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

# Sentinel for "the key is not in the configuration". Neither None nor [].
ABSENT: Any = object()

KEY = "set_aside_locations"


@dataclass(frozen=True)
class SetAsideDeclaration:
    """The declaration as read once per run.

    Attributes:
        state: One of ``absent``, ``malformed``, ``empty``, ``ok``.
        config_path: The configuration file actually loaded.
        key: Dotted ``<section>.set_aside_locations`` key looked in.
        offenders: For ``malformed``, (entry as written, reason) pairs.
        entries: For ``ok``, honoured (posix path without trailing slash, ground).
    """

    state: str
    config_path: str
    key: str
    offenders: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    entries: tuple[tuple[str, str], ...] = field(default_factory=tuple)


def _path_problem(path: Any) -> str | None:
    """Return why *path* is not a usable repo-relative directory, or None."""
    if not isinstance(path, str) or not path.strip():
        return "path is missing or empty"
    if PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute():
        return "path is absolute"
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        return "path contains '..'"
    if not parts:
        return "path names the repository root"
    return None


def _entry_problem(entry: Any) -> str | None:
    """Return why *entry* is not a valid ``{path, ground}`` object, or None."""
    if not isinstance(entry, dict):
        return "entry is not an object"
    problem = _path_problem(entry.get("path"))
    if problem:
        return problem
    ground = entry.get("ground")
    if not isinstance(ground, str) or not ground.strip():
        return "no ground stated"
    return None


def _normalised(path: str) -> str:
    """Normalise a valid declared path to posix form without trailing slash."""
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    return "/".join(parts)


def parse_declaration(raw: Any, section: str, config_path: Path | str) -> SetAsideDeclaration:
    """Classify the raw ``set_aside_locations`` value.

    Args:
        raw: The value as found in the configuration, or ``ABSENT``.
        section: Configuration section the value was read from.
        config_path: Configuration file actually loaded.

    Returns:
        SetAsideDeclaration: The single result for this run. One bad entry
        voids the whole declaration (state ``malformed``, no entries honoured).
    """
    key = f"{section}.{KEY}"
    where = str(config_path)
    if raw is ABSENT:
        return SetAsideDeclaration("absent", where, key)
    if not isinstance(raw, list):
        shown = json.dumps(raw, default=repr)
        return SetAsideDeclaration("malformed", where, key, offenders=((shown, "value is not a list"),))
    offenders = tuple(
        (json.dumps(entry, default=repr), problem)
        for entry in raw
        if (problem := _entry_problem(entry))
    )
    if offenders:
        return SetAsideDeclaration("malformed", where, key, offenders=offenders)
    if not raw:
        return SetAsideDeclaration("empty", where, key)
    entries = tuple((_normalised(e["path"]), e["ground"]) for e in raw)
    return SetAsideDeclaration("ok", where, key, entries=entries)


def is_set_aside(decl: SetAsideDeclaration, folder: str) -> tuple[bool, str | None]:
    """Answer whether *folder* lies at or below a declared location.

    Args:
        decl: The parsed declaration.
        folder: Repo-relative folder path (either separator).

    Returns:
        tuple[bool, str | None]: (set_aside, ground). The deepest containing
        entry supplies the ground; the first listed wins a tie. Anything but
        state ``ok`` sets nothing aside.
    """
    if decl.state != "ok":
        return False, None
    folder_parts = tuple(p for p in folder.replace("\\", "/").split("/") if p not in ("", "."))
    best: tuple[int, str] | None = None
    for path, ground in decl.entries:
        parts = tuple(path.split("/"))
        if folder_parts[: len(parts)] == parts and (best is None or len(parts) > best[0]):
            best = (len(parts), ground)
    return (True, best[1]) if best else (False, None)


def print_declaration_status(decl: SetAsideDeclaration) -> None:
    """Print the unreadable / uninterpretable statement; silent otherwise."""
    if decl.state == "absent":
        print(
            f"⚠️  The set-aside declaration could not be read: key {decl.key} "
            f"is absent from {decl.config_path}. Every folder is judged.\n"
        )
    elif decl.state == "malformed":
        print(
            f"⚠️  The set-aside declaration could not be interpreted ({decl.key} in "
            f"{decl.config_path}). Nothing is set aside; every folder is judged."
        )
        for entry, reason in decl.offenders:
            print(f"   - entry {entry}: {reason}")
        print()


def partition_folders(decl: SetAsideDeclaration, folders: set[str]) -> tuple[set[str], dict[str, str]]:
    """Split touched folders into judged ones and set-aside ones with their ground.

    Args:
        decl: The parsed declaration.
        folders: Repo-relative parent folders of the staged files.

    Returns:
        tuple[set[str], dict[str, str]]: (judged folders, {set-aside folder: ground}).
        The repository root (".") is neither.
    """
    judged: set[str] = set()
    aside: dict[str, str] = {}
    for folder in folders:
        if folder == ".":
            continue
        is_aside, ground = is_set_aside(decl, folder)
        if is_aside:
            aside[folder] = ground or ""
        else:
            judged.add(folder)
    return judged, aside


def print_set_aside_report(judged_count: int, aside: dict[str, str]) -> None:
    """Print the judged and set-aside counts as two figures, naming each set-aside folder.

    Silent when nothing was set aside, so a run with no declaration reads as before.
    A run that judged nothing says so; it is never a clean pass.
    """
    if not aside:
        return
    print(f"   {judged_count} folders judged, {len(aside)} folders set aside (not judged)")
    for folder in sorted(aside):
        print(f"   - {folder}/ set aside: {aside[folder]}")
    if judged_count == 0:
        print("   0 folders were judged: nothing was checked against the limit.")
    print()
