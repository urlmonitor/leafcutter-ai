"""
MODULE: build_install_guard
GOAL: In the copy layout, keep an item the adopter edited in place
    (BP-1500g-2-iii), name it once, and keep the manifest's account of what is
    really installed honest.
BUSINESS CONTEXT: Where the installed folders are copies rather than links, the
    copy step overwrote every adopter edit without a word. An edit is told from
    an older package version by comparing the installed copy with what the
    PREVIOUS build recorded for it in ``.build_manifest.json``. Without a usable
    record the two look the same, so the item is kept (ADR-041 section 1); the
    mirror under ``.gemini`` follows the same winner (section 5) and the output
    root keeps the package's version.
ARCHITECTURE: A leaf module (stdlib only at import time, so
    ``build_ownership`` and ``build_capability_merge`` can import it). Run state
    is set once per build by ``begin``. ``guarded_copytree`` is the copy step
    for the shared shim path; any directory that is not one of the five family
    folders or ``.gemini`` is copied exactly as before.

    The record stays ONE record: an ``output_mappings`` entry gains a field only
    where the file on disk is not the current render --
    ``installed_hash`` (what the package really installed there; null when
    unknown), ``output_root_hash`` (the same for the output-root file),
    ``carried_hash`` (adopter bytes this build copied into a mirror, which are
    therefore not a further edit and never the package's baseline) and
    ``kept_hash`` / ``kept_absent`` (what a kept item's file holds, or that it
    was not installed; the output-drift gate accepts exactly that).

    A run that drops an entry (a family or platform turned off, a section that
    could not be computed) leaves the copy installed, so what is known about it
    moves to the manifest's own ``install_record`` key. Readers of
    ``output_mappings`` never see it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

_log = logging.getLogger(__name__)

FAMILIES = ("agents", "skills", "commands", "hooks", "workflows")
# .gemini folder -> the .claude family it mirrors. Claude Code's workflow
# scripts have no mirror; commands mirror under .gemini/workflows.
MIRRORS = {"agents": "agents", "skills": "skills", "workflows": "commands", "hooks": "hooks"}


class _Run:
    """State of the current build: previous record, reported names, carries."""

    target_root: Path | None = None
    previous: dict[str, Any] = {}
    reported: set[str] = set()
    carried: dict[str, str] = {}
    kept: set[str] = set()


class _Mirror(NamedTuple):
    """What the mirror step must leave alone and what it must carry over."""

    skip: set[str]
    carry: list[Path]


def begin(
    target_root: Path, previous_mappings: dict[str, Any], install_record: object = None
) -> None:
    """Start a build: remember the record as it stood before this run.

    Args:
        target_root: Root of the target project.
        previous_mappings: The previous manifest's ``output_mappings``.
        install_record: Its ``install_record``; a mapping entry wins over it.
    """
    carried_over = install_record if isinstance(install_record, dict) else {}
    _Run.target_root = target_root.resolve()
    _Run.previous = {**carried_over, **previous_mappings}
    _Run.reported = set()
    _Run.carried = {}
    _Run.kept = set()


def note_reported(name: str) -> None:
    """Remember a name already printed as a collision this run."""
    _Run.reported.add(name)


def _previous_entry(target_root: Path, key: str) -> dict[str, Any] | None:
    if target_root.resolve() != _Run.target_root:
        return None
    entry = _Run.previous.get(key)
    return entry if isinstance(entry, dict) else None


def _installed_baseline(entry: dict[str, Any] | None) -> str | None:
    if entry is None:
        return None
    return entry["installed_hash"] if "installed_hash" in entry else entry.get("expected_output_hash")


def hash_file(path: Path) -> str | None:
    """CRLF-normalised SHA-256, as the manifest records it; None if unreadable."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        _log.warning("could not read %s, so it is treated as edited: %s", path, exc)
        return None
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def _item_of(family: str, rel: Path) -> str:
    """A skill is its whole folder; in every other family a file is an item."""
    return rel.parts[0] if family == "skills" else rel.as_posix()


def _shipped_items(source: Path, family: str) -> dict[str, list[Path]]:
    """``{item: [shipped relative file]}`` for one family's package output."""
    items: dict[str, list[Path]] = {}
    for path in sorted(source.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            rel = path.relative_to(source)
            items.setdefault(_item_of(family, rel), []).append(rel)
    return items


def _blocked_path(installed: Path, rel: Path) -> bool:
    """Whether copying *rel* would write through a link or over a non-folder."""
    current = installed
    for index, part in enumerate(rel.parts):
        current = current / part
        if current.is_symlink():
            return True
        if index < len(rel.parts) - 1 and current.exists() and not current.is_dir():
            return True
    return False


def _file_edited(
    target_root: Path, installed: Path, source: Path, rel: Path, twin: Path | None
) -> bool:
    """Whether the installed copy of *rel* is something the package did not put there."""
    if _blocked_path(installed, rel):
        return True
    path = installed / rel
    if not path.exists():
        return False
    current = hash_file(path) if path.is_file() else None
    if current is None:
        return True
    if current == hash_file(source / rel):
        return False
    entry = _previous_entry(target_root, path.relative_to(target_root).as_posix())
    fields = entry or {}
    # The previous run's render is package content even if its install died.
    known = {_installed_baseline(entry), fields.get("expected_output_hash")}
    known.add(fields.get("carried_hash"))
    if twin is not None and (twin / rel).is_file():
        known.add(hash_file(twin / rel))
    return current not in known


def _foreign_folder(installed: Path, item: str, rels: list[Path]) -> bool:
    """A skill folder that holds files, none of which the package ships."""
    folder = installed / item
    if any((installed / rel).exists() for rel in rels) or not folder.is_dir():
        return False
    return any(p.is_file() and "__pycache__" not in p.parts for p in folder.rglob("*"))


def edited_items(
    target_root: Path, installed: Path, source: Path, family: str, twin: Path | None = None
) -> set[str]:
    """The shipped items of one installed family folder that must be kept.

    Args:
        target_root: Root of the target project.
        installed: The installed folder, e.g. ``<target>/.claude/skills``.
        source: The package's current output for it.
        family: The family name, which decides what one item is.
        twin: For a mirror, the ``.claude`` folder it mirrors; a file equal to
            its twin is a copy of it, not a further edit.

    Returns:
        Item names (skills) or family-relative file paths (other families).
        Empty when *installed* is a link or does not exist.
    """
    if installed.is_symlink() or not installed.is_dir():
        return set()
    return {
        item
        for item, rels in _shipped_items(source, family).items()
        if any(_file_edited(target_root, installed, source, rel, twin) for rel in rels)
        or (family == "skills" and _foreign_folder(installed, item, rels))
    }


def _report(token: str) -> None:
    if token not in _Run.reported:
        from build_capability_merge import report_capability_collision  # noqa: PLC0415 (cycle)

        report_capability_collision(token, "adopter")


def _skipping(source: Path, skip: set[str]) -> Callable[[str, list[str]], set[str]]:
    """A ``copytree`` ignore callback leaving out the relative paths in *skip*."""

    def ignore(directory: str, names: list[str]) -> set[str]:
        base = Path(directory).relative_to(source)
        return {name for name in names if (base / name).as_posix() in skip}

    return ignore


def _copy(source: Path, target: Path, skip: set[str]) -> None:
    try:
        shutil.copytree(source, target, ignore=_skipping(source, skip), dirs_exist_ok=True)
    except OSError as exc:
        _log.warning("could not copy %s to %s: %s", source, target, exc)
        raise


def _own_edit(target_root: Path, mirror: Path, package: Path, rels: list[Path], twin: Path) -> bool:
    """Whether the mirror holds an edit of its own, known from its own record."""
    return any(
        _file_edited(target_root, mirror, package, rel, twin)
        and _installed_baseline(
            _previous_entry(target_root, (mirror / rel).relative_to(target_root).as_posix())
        )
        is not None
        for rel in rels
    )


def _plan_mirror(target_root: Path, source: Path, canonical: Path, folder: str) -> _Mirror:
    """Decide, for one mirror folder, which items follow the adopter's copy."""
    family = MIRRORS[folder]
    claude = target_root / ".claude" / family
    claude_kept = edited_items(target_root, claude, source.parent / family, family)
    mirror, package = canonical / folder, source / folder
    mirror_kept = edited_items(
        target_root, mirror, package, family, None if claude.is_symlink() else claude
    )
    plan = _Mirror(set(), [])
    for item, rels in _shipped_items(package, family).items():
        if item not in claude_kept and item not in mirror_kept:
            continue
        plan.skip.add(item)
        if item not in claude_kept:
            _report(item if family == "skills" else f".gemini/{folder}/{item}")
        elif item not in mirror_kept:
            plan.carry.extend(rel for rel in rels if (claude / rel).is_file())
        elif _own_edit(target_root, mirror, package, rels, claude):
            _report(f".gemini/{folder}/{item}")
    return plan


def _note_kept(
    target_root: Path, folder: Path, source: Path, family: str, items: set[str]
) -> None:
    """Remember every shipped file of the kept *items* installed under *folder*."""
    shipped = _shipped_items(source, family)
    for item in items:
        for rel in shipped.get(item, []):
            _Run.kept.add((folder / rel).relative_to(target_root).as_posix())


def _carry(target_root: Path, claude: Path, mirror: Path, rels: Iterable[Path]) -> None:
    """Copy the adopter's kept files into the mirror the package filled."""
    for rel in rels:
        target = mirror / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(claude / rel, target)
        except OSError as exc:
            _log.warning("could not carry %s into the mirror: %s", claude / rel, exc)
            raise
        digest = hash_file(target)
        if digest is not None:
            _Run.carried[target.relative_to(target_root).as_posix()] = digest


def install_mirrors(source: Path, canonical: Path, dry_run: bool = False) -> None:
    """Install the mirrored family folders of ``.gemini``.

    Args:
        source: ``<output_root>/gemini``.
        canonical: ``<target>/.gemini``, a real directory.
        dry_run: Report only; write nothing.
    """
    target_root = canonical.parent
    for folder, family in MIRRORS.items():
        if not (source / folder).is_dir():
            continue
        plan = _plan_mirror(target_root, source, canonical, folder)
        _note_kept(target_root, canonical / folder, source / folder, family, plan.skip)
        if dry_run:
            continue
        _copy(source / folder, canonical / folder, plan.skip)
        _carry(target_root, target_root / ".claude" / family, canonical / folder, plan.carry)


def family_of(canonical: Path) -> str | None:
    """The family *canonical* installs, when it is a ``.claude`` family folder."""
    if canonical.parent.name == ".claude" and canonical.name in FAMILIES:
        return canonical.name
    return None


def guarded_copytree(source: Path, canonical: Path, dry_run: bool = False) -> set[str]:
    """Copy *source* over *canonical*, leaving the adopter's edited items alone.

    Args:
        source: The package's current output folder.
        canonical: The folder to install into.
        dry_run: Report only; write nothing.

    Returns:
        The immediate child names of *canonical* holding a kept item.
    """
    family = family_of(canonical)
    if canonical.name == ".gemini":
        if not dry_run:
            _copy(source, canonical, set(MIRRORS))
        install_mirrors(source, canonical, dry_run)
        return set()
    kept: set[str] = set()
    if family is not None:
        kept = edited_items(canonical.parent.parent, canonical, source, family)
        _note_kept(canonical.parent.parent, canonical, source, family, kept)
    if not dry_run:
        _copy(source, canonical, kept)
    for item in sorted(kept):
        _report(item if family == "skills" else f".claude/{family}/{item}")
    return {item.split("/")[0] for item in kept}


def _output_root_file(output_root: Path, key: str) -> Path | None:
    """The output-root file behind a family or mirror key; None for any other."""
    parts = key.split("/")
    if len(parts) > 2 and parts[0] == ".claude" and parts[1] in FAMILIES:
        return output_root.joinpath(*parts[1:])
    if len(parts) > 2 and parts[0] == ".gemini" and parts[1] in MIRRORS:
        return output_root.joinpath("gemini", *parts[1:])
    return None


def _container(target_root: Path, key: str) -> Path:
    parts = key.split("/")
    return target_root / parts[0] if parts[0] == ".gemini" else target_root / parts[0] / parts[1]


def _installed_fields(
    previous: dict[str, Any] | None, installed: Path, key: str, expected: str | None
) -> dict[str, Any]:
    """What must be said about the installed file beyond the current render."""
    last = previous or {}
    if not installed.is_file():
        absent = not installed.exists() and (key in _Run.kept or last.get("kept_absent"))
        return {"kept_absent": True} if absent else {}
    fields: dict[str, Any] = {}
    current = hash_file(installed)
    if current != expected:
        baseline = _installed_baseline(previous)
        # Whatever the previous run rendered is what is really installed here.
        package = {baseline, last.get("expected_output_hash")}
        fields["installed_hash"] = current if current in package else baseline
        if current is not None and (key in _Run.kept or current == last.get("kept_hash")):
            fields["kept_hash"] = current
    carried = _Run.carried.get(key) or last.get("carried_hash")
    if current is not None and current == carried:
        fields["carried_hash"] = current
    return fields


def _annotate(
    entry: dict[str, Any], previous: dict[str, Any] | None, installed: Path, output: Path, key: str
) -> None:
    """Add to *entry* only what differs from the current render on disk."""
    for field in ("installed_hash", "output_root_hash", "carried_hash", "kept_hash", "kept_absent"):
        entry.pop(field, None)
    expected = entry.get("expected_output_hash")
    if output.is_file() and previous is not None and hash_file(output) != expected:
        entry["output_root_hash"] = previous.get(
            "output_root_hash", previous.get("expected_output_hash")
        )
    entry.update(_installed_fields(previous, installed, key, expected))


def _tracked_file(target_root: Path, output_root: Path, key: str) -> Path | None:
    """The output-root file for *key*, when its installed folder is a real copy."""
    output = _output_root_file(output_root, key)
    if output is None:
        return None
    container = _container(target_root, key)
    return None if container.is_symlink() or not container.is_dir() else output


def _dropped_entries(
    target_root: Path, output_root: Path, mappings: dict[str, Any]
) -> dict[str, Any]:
    """Knowledge about installed copies this run's mappings no longer name."""
    if target_root.resolve() != _Run.target_root:
        return {}
    dropped: dict[str, Any] = {}
    for key, previous in _Run.previous.items():
        if key in mappings or not isinstance(previous, dict):
            continue
        installed = target_root / key
        if _tracked_file(target_root, output_root, key) is None or not installed.is_file():
            continue
        fields = _installed_fields(previous, installed, key, None)
        fields.pop("kept_hash", None)
        dropped[key] = fields
    return dropped


def record_installed_state(target_root: Path, output_root: Path) -> None:
    """Make the manifest describe what is really installed as a copy.

    Run after the manifest is written (so a run that installs nothing does not
    claim the new version as installed) and again after the install. A content
    the package did not install is never taken over: the previous baseline is
    carried instead. Link-layout folders are left as before.

    Args:
        target_root: Root of the target project.
        output_root: The consolidated output directory.
    """
    manifest_path = target_root / ".build_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        mappings = manifest["output_mappings"]
        before = json.dumps(manifest, sort_keys=True)
        for key, entry in mappings.items():
            output = _tracked_file(target_root, output_root, key)
            if output is not None:
                previous = _previous_entry(target_root, key)
                _annotate(entry, previous, target_root / key, output, key)
        manifest.pop("install_record", None)
        dropped = _dropped_entries(target_root, output_root, mappings)
        if dropped:
            manifest["install_record"] = dropped
        if json.dumps(manifest, sort_keys=True) != before:
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
                newline="\n",
            )
    except (OSError, ValueError, KeyError) as exc:
        _log.warning("could not record the installed state in %s: %s", manifest_path, exc)


def write_build_manifest(package_root: Path, dry_run: bool, target_root: Path, config: dict) -> str:
    """``build_helpers.write_build_manifest`` plus the installed-state account."""
    from build_helpers import write_build_manifest as write  # noqa: PLC0415 (cycle)

    error = write(package_root, dry_run=dry_run, target_root=target_root, config=config)
    if not dry_run:  # also after a failed computation, which emptied the mappings
        record_installed_state(target_root, target_root / config.get("output_root", ".leafcutter"))
    return error


def install_shims(target_root: Path, **kwargs: Any) -> list[dict[str, str]]:
    """``build_helpers.install_shims`` plus the installed-state account."""
    from build_helpers import install_shims as install  # noqa: PLC0415 (cycle)

    results = install(target_root, **kwargs)
    if not kwargs.get("dry_run"):
        record_installed_state(target_root, kwargs["output_root"])
    return results


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:00 [python-coder/BP-1500g-2-iii]: New module. The copy step behind
#   install_shims overwrote adopter edits in all five families. The verdict is
#   per item against the previous run's recorded hash; extra entry fields carry
#   the baseline when a run keeps or does not install a file, because
#   expected_output_hash must stay the current render for the drift gates.
#   (#TICKETLESS reason=fast-lane-bp-1500g-2-iii)
# - 2026-12-24 15:00 [python-coder/BP-1500g-2-iii]: Three review defects: entries
#   dropped by a run are kept in install_record; the previous render counts as
#   package content, so an interrupted install does not freeze items; kept_hash
#   and kept_absent let the drift gate accept what was kept.
#   (#TICKETLESS reason=fast-lane-bp-1500g-2-iii)
# ====================================================================
