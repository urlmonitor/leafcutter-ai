"""
MODULE: build_shim_paths
GOAL: Publish the list of shim paths (the build's own ``shim_map`` and
    ``file_shims``) as ``config/shim_paths.json`` under the output root, so the
    deployed workspace maker can read the one list instead of restating it
    (BO-4300b-4-iii).
BUSINESS CONTEXT: The workspace maker's readiness check must refuse a workspace
    whose shim paths a stray bare build turned into uncommitted links. The shim
    paths live only in ``build_helpers``; the maker (``worktree_readiness.py``)
    is deployed stdlib-only and cannot import it, so the build writes the list
    where the maker can read it.
ARCHITECTURE: An internal build phase with the ``(output_root, config, dry_run,
    force)`` calling convention, registered in ``build.py``. The file is a
    generated declaration, like ``config/knowledge_sink.json``; the reader is
    ``worktree_readiness.shim_paths``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from build_colors import info as _info
from build_helpers import file_shims, shim_map
from build_phases import build_knowledge_sink_declaration

_log = logging.getLogger(__name__)

DECLARATION = Path("config") / "shim_paths.json"


def shim_path_list() -> list[str]:
    """Every shim path (directory shims then file shims), canonical spelling, in build order."""
    return [canonical for canonical, _output in (*shim_map, *file_shims)]


def _ensure_gitignored(config_dir: Path) -> None:
    """List ``shim_paths.json`` once in ``<config_dir>/.gitignore``, as ``knowledge_sink.json`` is.

    The file is generated per build, and a project that commits its ``config/`` (DIAGraph) must not
    track it. Every other line is left untouched; an I/O failure is logged at WARNING and not raised
    (the ignore rule is a safeguard; losing it must not abort the build).
    """
    ignore = config_dir / ".gitignore"
    name = DECLARATION.name
    try:
        existing = ignore.read_text(encoding="utf-8") if ignore.is_file() else ""
        if name in (line.strip() for line in existing.splitlines()):
            return
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        config_dir.mkdir(parents=True, exist_ok=True)
        with ignore.open("a", encoding="utf-8") as handle:
            handle.write(f"{prefix}{name}\n")
    except OSError as exc:
        _log.warning("build_shim_paths_declaration: could not update %s: %s", ignore, exc)


def build_shim_paths_declaration(output_root: Path, config: dict[str, Any], dry_run: bool, force: bool) -> int:
    """Write ``<output_root>/config/shim_paths.json``; return 1 when it was written, else 0.

    The file is rewritten only when its content differs, so a rebuild is idempotent.
    """
    path = output_root / DECLARATION
    text = json.dumps({"shim_paths": shim_path_list()}, indent=2) + "\n"
    if dry_run:
        _info(f"would write {path}")
        return 0
    _ensure_gitignored(path.parent)
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            return 0
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        _log.warning("build_shim_paths_declaration: could not write %s: %s", path, exc)
        raise
    _info(f"wrote {path}")
    return 1


def build_install_declarations(output_root: Path, config: dict[str, Any], dry_run: bool, force: bool) -> int:
    """Run the knowledge-sink declaration phase, then the shim-paths declaration phase; sum their counts.

    One registered phase for both, so ``build.py`` (over its file-size limit) does not grow.
    """
    return (build_knowledge_sink_declaration(output_root, config, dry_run, force)
            + build_shim_paths_declaration(output_root, config, dry_run, force))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-15 [python-coder/BO-4300b-4-iii]: (#TICKETLESS reason=quick-fix-ac-first)
#   Created. The shim path list has one source (build_helpers.shim_map and
#   file_shims); the deployed maker cannot import it, so this phase publishes
#   it into the output root rather than restating it by hand in
#   worktree_readiness.py. build.py registers it through build_install_declarations,
#   which also runs the knowledge-sink declaration, so build.py does not grow
#   (it is over its file-size limit). The file is listed in config/.gitignore
#   beside knowledge_sink.json (a project that commits its config/ must not
#   track a generated file). (ADR-018)
# ====================================================================
