"""
MODULE: kernel.standalone_agent.catalog
GOAL: Discover every role the installed build knows about from the build-generated
    ``role_catalog.json`` manifest, so the launcher can distinguish a role the catalog
    recognizes from one it has never heard of without a per-role code path.
BUSINESS CONTEXT: DK-700a-5-i. The manifest is produced only by the build
    (``scripts/build_phases_agents_skills.build_agents``) from the canonical templates and
    the active registry; no second, hand-authored role list is read here or anywhere else.
ARCHITECTURE: install_root is the only base used to resolve the manifest, mirroring
    ``kernel.standalone_agent.schemas``'s install-relative, fail-closed asset resolution.
    ``kernel.standalone_agent.runner`` consults ``load_catalog`` before admitting a role,
    generically over whatever the manifest holds -- never over a hardcoded per-role tuple.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.standalone_agent.errors import fail_admission

#: install_root-relative path to the build-generated role-catalog manifest.
CATALOG_PATH = "role_catalog.json"


def _is_valid_role_entry(role: str, entry: Any) -> bool:
    """True when a catalog declaration for ``role`` is well-formed and self-consistent.

    A declaration describes the role. It can never redirect a provider to a
    different role's prompt, nor act as a grant to execute one.

    Args:
        role: The role id the entry is keyed under.
        entry: The catalog's own declaration for that role.

    Returns:
        bool: True when the entry's shape and cross-references are internally
            consistent for ``role``.
    """
    if not role or "/" in role or "\\" in role or not isinstance(entry, dict):
        return False
    # Keep these allowed roots aligned with _ROLE_CATALOG_PLATFORM_PRIORITY
    # in build_phases_agents_skills. A catalog cannot authorize a new root.
    if entry.get("compiled_prompt") not in (f"agents/{role}.md", f"gemini/agents/{role}.md"):
        return False
    if entry.get("output_contract") != f"{CATALOG_PATH}#/roles/{role}/contract":
        return False
    return isinstance(entry.get("contract"), dict)


def load_catalog(install_root: Path) -> dict[str, Any]:
    """Load the installed, build-generated role-catalog manifest.

    Args:
        install_root: The deployed .leafcutter install root (never the source checkout).

    Returns:
        dict: The parsed manifest, holding at least a ``roles`` mapping.

    Raises:
        AdmissionError: If the manifest is missing, unreadable, or malformed.
    """
    path = install_root / CATALOG_PATH
    if not path.is_file() or not path.resolve().is_relative_to(install_root):
        fail_admission(f"Missing installed asset '{CATALOG_PATH}'. No provider started.")
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail_admission(f"Installed role catalog '{CATALOG_PATH}' is unreadable or corrupt: {exc}")
    if not isinstance(catalog, dict) or type(catalog.get("version")) is not int or catalog["version"] != 1:
        fail_admission(f"Unsupported installed role catalog version in '{CATALOG_PATH}'")
    roles = catalog.get("roles")
    if not isinstance(roles, dict):
        fail_admission(f"Installed role catalog '{CATALOG_PATH}' is malformed")
    if any(not _is_valid_role_entry(role, entry) for role, entry in roles.items()):
        fail_admission(f"Invalid role entry in installed catalog '{CATALOG_PATH}'")
    return catalog


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-21 09:00 [python-coder]: New module. Gives the CLI/runner a
#   generic, build-sourced membership check so distinguishing a catalog-known
#   role from an unknown one never needs a per-role branch. (#DK-700a-5-i)
# ====================================================================
