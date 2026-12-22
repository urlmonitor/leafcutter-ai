"""
MODULE: scripts/ac_store/_rt_layout.py
GOAL: Decide, before any test session starts, whether the prepared copy the tests
    import is as new as its source, and refresh it only when the request asks
    (TQ-700d-3, TQ-700d-3-i, TQ-700d-3-ii).
BUSINESS CONTEXT: A change to the source proves nothing while the tests import an
    unchanged prepared copy: the run goes green on code that was never tested
    (KI-TQ-004, and the 2026-08-31 testing-quality known issue on a mutation
    probe that lands in the wrong copy). A stale
    copy is refused with the source files that differ, or rebuilt on request.
ARCHITECTURE: A workspace is ``<root>/.leafcutter`` (the prepared copy) beside
    ``<root>/leafcutter-ai`` (the package source). Staleness is judged by file
    content only, never by modification time. The source-to-copy pairs come from
    the build's own declarations: ``AC_STORE_DEPLOY_MAP`` (read from the package's
    ``build_phases_ac_store.py``) and the verbatim ``templates/scripts/*.py``
    copy of ``build_template_standalone_scripts``; no second path table is kept
    here. A refresh runs the workspace's own ``build.py`` with an explicit
    ``--target-dir`` and never writes through a symlinked prepared copy. A root
    with no prepared copy is fresh with ``prepared_copy`` None.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import importlib
import logging
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("run_tests")

BUILD_TIMEOUT_SECONDS = 600
_ERROR_TAIL = 20000


@dataclass
class LayoutVerdict:
    """What the layout check found: ``layout`` is fresh | rebuilt | refused."""

    layout: str
    prepared_copy: str | None = None
    stale_sources: list[str] = field(default_factory=list)
    reason: str | None = None
    cause: str | None = None


def _workspace(root: Path) -> tuple[Path, Path] | None:
    """``(prepared_copy, package_root)`` when *root* holds both, else None."""
    prepared, pkg = root / ".leafcutter", root / "leafcutter-ai"
    if prepared.is_dir() and (pkg / "scripts" / "build.py").is_file() and (pkg / "templates").is_dir():
        return prepared, pkg
    return None


def _deploy_map(pkg: Path) -> tuple[tuple[str, str], ...]:
    """``AC_STORE_DEPLOY_MAP`` as declared by the package's own build module."""
    scripts = str(pkg / "scripts")
    sys.path.insert(0, scripts)
    try:
        return importlib.import_module("build_phases_ac_store").AC_STORE_DEPLOY_MAP
    finally:
        sys.path.remove(scripts)


def _pairs(prepared: Path, pkg: Path) -> list[tuple[str, Path]]:
    """``(repo-relative source, prepared file)`` for every file the build copies verbatim."""
    pairs = [(src, prepared / "scripts" / "ac_store" / dest) for src, dest in _deploy_map(pkg)]
    standalone = pkg / "templates" / "scripts"
    names = sorted(f.name for f in standalone.glob("*.py")) if standalone.is_dir() else []
    if (standalone / "precommit-autofix.json").is_file():
        names.append("precommit-autofix.json")
    pairs.extend((f"templates/scripts/{n}", prepared / "scripts" / n) for n in names)
    return pairs


def _differs(source: Path, copy: Path) -> bool:
    """True when *copy* is absent or its bytes differ from *source*'s."""
    try:
        return not copy.is_file() or source.read_bytes() != copy.read_bytes()
    except OSError as exc:
        logger.warning("cannot compare %s with %s: %s", source, copy, exc)
        raise


def stale_sources(prepared: Path, pkg: Path) -> list[str]:
    """Repo-relative sources whose prepared counterpart differs in content (sorted)."""
    stale = []
    for src_rel, copy in _pairs(prepared, pkg):
        source = pkg / src_rel
        if source.is_file() and _differs(source, copy):
            stale.append(src_rel)
    return sorted(stale)


def _refresh(root: Path, pkg: Path) -> str | None:
    """Rebuild the workspace's own prepared copy; None on success, else the build's verbatim error."""
    if (root / ".leafcutter").is_symlink():
        return "the prepared copy is a symlink to a shared install; it is never rebuilt through the link"
    cmd = [sys.executable, str(pkg / "scripts" / "build.py"), "--target-dir", str(root)]
    try:
        proc = subprocess.run(cmd, cwd=str(pkg), capture_output=True, text=True,
                              timeout=BUILD_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("the layout refresh could not run: %s", exc)
        return f"the refresh build could not run: {exc}"
    if proc.returncode == 0:
        return None
    text = (proc.stderr or "").strip() or (proc.stdout or "").strip()
    return f"the refresh build exited {proc.returncode}: {text[-_ERROR_TAIL:]}"


def _refused(prepared: Path, stale: list[str]) -> LayoutVerdict:
    """The refusal for *stale* sources."""
    return LayoutVerdict("refused", str(prepared), stale, "layout_stale",
                         "the prepared copy differs in content from its source: " + ", ".join(stale)
                         + " (ask for a refresh, or rebuild the workspace)")


def check_layout(root: Path, refresh: bool) -> LayoutVerdict:
    """Judge the prepared copy of the workspace at *root*; refresh it only when *refresh* is set."""
    found = _workspace(root.resolve())
    if found is None:
        copy = root.resolve() / ".leafcutter"
        return LayoutVerdict("fresh", str(copy) if copy.is_dir() else None)
    prepared, pkg = found
    stale = stale_sources(prepared, pkg)
    if not stale:
        return LayoutVerdict("fresh", str(prepared))
    if not refresh:
        return _refused(prepared, stale)
    error = _refresh(root.resolve(), pkg)
    if error is None:
        stale = stale_sources(prepared, pkg)
        error = None if not stale else "the rebuilt copy still differs from: " + ", ".join(stale)
    if error is not None:
        return LayoutVerdict("refused", str(prepared), stale, "layout_refresh_failed", error)
    return LayoutVerdict("rebuilt", str(prepared))
