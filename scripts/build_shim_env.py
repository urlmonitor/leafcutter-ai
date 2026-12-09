"""
MODULE: build_shim_env
GOAL: Read the shim strategy a build run is DECLARED to use (the
    ``LEAFCUTTER_SHIM_STRATEGY`` environment variable overrides the config)
    and resolve the method it can actually use; and, when the workspace maker
    asks (``LEAFCUTTER_SHIM_KEEP_LINKS``), say which existing links a copy
    build leaves in place (BO-4300b-4-ii).
BUSINESS CONTEXT: The workspace maker (``worktree.py``) tells its install
    build to copy, never link, so no link creation happens anywhere on the
    ensure path (BO-4300b-4). Split out of ``build_helpers.py`` because that
    file is already over its file-size limit and may not grow.
ARCHITECTURE: Standalone, no shared state; imported by ``build_helpers.py``
    (``install_shims``). Part of the build tool itself, run from the source
    tree -- never deployed into a consumer install, so no deploy-manifest
    entry is needed.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from build_shim_probe import resolve_effective_shim_strategy

_log = logging.getLogger(__name__)

# Set by the workspace maker beside LEAFCUTTER_SHIM_STRATEGY=copy (BO-4300b-4-ii).
KEEP_LINKS_ENV = "LEAFCUTTER_SHIM_KEEP_LINKS"


def declared_shim_strategy(config: dict[str, Any]) -> str:
    """Return the declared shim strategy; ``LEAFCUTTER_SHIM_STRATEGY`` (set by the workspace maker) wins.

    BO-4300b-4: a workspace build is told to copy, never link, so no link
    creation happens anywhere on the ensure path.
    """
    return os.environ.get("LEAFCUTTER_SHIM_STRATEGY") or config.get("shim_strategy", "auto")


def effective_shim_strategy(config: dict[str, Any], target_root: Path) -> str:
    """Return the shim method this run can actually use for *config* under *target_root*.

    The declared strategy (``declared_shim_strategy``) is recomputed through
    ``build_shim_probe.resolve_effective_shim_strategy`` (ADR-041 section 1),
    exactly as ``install_shims`` did before this module existed.
    """
    return resolve_effective_shim_strategy(declared_shim_strategy(config), target_root)


def kept_link(canonical_path: Path, canonical_rel: str, output_rel: str) -> dict[str, str] | None:
    """The shim result for a link left in place under a copy build, or None to shim as usual.

    BO-4300b-4-ii: only when the workspace maker asks (``LEAFCUTTER_SHIM_KEEP_LINKS=1``). A shim path
    that is already a link, resolving inside the project to the shim's own output, is left as it is:
    the maker would restore that committed link after the build anyway, and copying over it first
    lets a post-build step edit one file while the shim path shows another. Nothing is created, so
    the maker's no-link guarantee holds; a link anywhere else is replaced by a copy as before.
    """
    if os.environ.get(KEEP_LINKS_ENV) != "1" or not canonical_path.is_symlink():
        return None
    target_root = canonical_path.parents[len(Path(canonical_rel).parts) - 1]
    try:
        resolved = canonical_path.resolve(strict=True)
        root = target_root.resolve(strict=True)
    except OSError as exc:
        _log.warning("build_shim_env: %s does not resolve, so it is not kept: %s", canonical_path, exc)
        return None
    output_parts = Path(output_rel).parts
    if not resolved.is_relative_to(root) or resolved.parts[-len(output_parts):] != output_parts:
        return None
    return {"canonical": canonical_rel, "target": output_rel, "method": "kept (existing link)"}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-10-09 12:00 [python-coder/EPIC-EveryPieceOfSeparateWorkGetsItsWorkspace/05]: (#EPIC-EveryPieceOfSeparateWorkGetsItsWorkspace/05)
#   Created: moved out of build_helpers.py (over its file-size limit) so the
#   workspace maker's LEAFCUTTER_SHIM_STRATEGY override (BO-4300b-4) adds no
#   lines there. (ADR-018)
# - 2026-12-09 [python-coder/BO-4300b-4-ii]: (#TICKETLESS reason=quick-fix-ac-first)
#   Added kept_link and KEEP_LINKS_ENV: under the maker's copy request a shim
#   path already linked to the shim's own output is left in place. DIAGraph's
#   declared install command edits the output after build.py; the copy hid
#   that edit from the shim path, the maker's restore put the committed link
#   back, and check-output-drift refused every first commit in the workspace.
#   (ADR-018)
# ====================================================================
