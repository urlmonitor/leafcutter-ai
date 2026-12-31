"""
MODULE: kernel.standalone_agent.families.planning.store
GOAL: Read the consumer's requirement store and product-truth store, and the paths a planning
    assignment names, through the one budgeted reader.
BUSINESS CONTEXT: DK-700a-5-x. A path the caller spells is held to the build pair's path
    rules; a store document is found by its id and must name exactly that file.
ARCHITECTURE: Every failure is an admission refusal. A YAML date, also as a mapping key, is
    read as its ISO text once, here.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

import yaml

from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.families.build_paths import (
    is_permitted, is_plain_relative, resolves_as_written,
)
from kernel.standalone_agent.families.sources import Sources

AC_ROOT = "docs/acceptance-criteria"
TRUTH_ROOT = "docs/product-truth"


def normalised(value: Any) -> Any:
    """``value`` with every date, also as a key, written as its ISO text."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {normalised(key): normalised(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalised(item) for item in value]
    return value


def component_key(name: object) -> str:
    """One component however it is spelled: '-' and '_' are the same character."""
    return str(name).replace("_", "-")


def _mapping(text: str, label: str, loader: Any) -> dict[str, Any]:
    """Parse one document that must be an object."""
    try:
        data = normalised(loader(text))
    except (yaml.YAMLError, ValueError, TypeError, RecursionError, MemoryError) as exc:
        fail_admission(f"Unreadable {label}: {type(exc).__name__}")
    if not isinstance(data, dict) or not all(isinstance(key, str) for key in data):
        fail_admission(f"The {label} is not an object")
    return data


def supplied_json(sources: Sources, relative: str, label: str) -> dict[str, Any]:
    """Read a JSON file the caller named, refusing an aliased or protected spelling."""
    if not is_permitted(sources.workspace, relative):
        fail_admission(f"{label} {relative!r} is not a permitted path")
    return _mapping(sources.read(relative, label), label, json.loads)


def stored_text(sources: Sources, relative: str, label: str) -> str:
    """Read one store file that must be exactly the file its name spells."""
    if not (is_plain_relative(relative) and resolves_as_written(sources.workspace, relative)):
        fail_admission(f"{label} {relative!r} is not a plain store path")
    return sources.read(relative, label)


def stored_json(sources: Sources, relative: str, label: str) -> dict[str, Any]:
    """Read one JSON document of the product-truth store (path below that store)."""
    text = stored_text(sources, f"{TRUTH_ROOT}/{relative}", label)
    return _mapping(text, label, json.loads)


def has_artifact(sources: Sources, relative: str) -> bool:
    """True if the product-truth store holds ``relative``."""
    return (sources.workspace / TRUTH_ROOT / relative).is_file()


def dataset(sources: Sources, name: object) -> dict[str, Any]:
    """The stored dataset called ``name``."""
    data = stored_json(sources, f"mock-data/{name}.mock.json", "dataset")
    if data.get("id") != name:
        fail_admission(f"The stored dataset does not describe {name}")
    return data


def mockup(sources: Sources, name: str) -> dict[str, Any]:
    """The stored mockup called ``name``."""
    data = stored_json(sources, f"mockups/{name}.mockup.json", "mockup")
    if data.get("id") != name:
        fail_admission(f"The stored mockup does not describe {name}")
    return data


def _names(sources: Sources, folder: str, suffix: str) -> list[str]:
    """The ids of one kind of stored artifact (names only, nothing is read)."""
    base = sources.workspace / TRUTH_ROOT / folder
    return [path.relative_to(base).as_posix().removesuffix(suffix)
            for path in sorted(base.rglob(f"*{suffix}"))]


def all_datasets(sources: Sources) -> dict[str, dict[str, Any]]:
    """Every stored dataset by id (the canonical-dataset rule needs all of them)."""
    return {name: dataset(sources, name)
            for name in _names(sources, "mock-data", ".mock.json")}


def all_mockups(sources: Sources) -> dict[str, dict[str, Any]]:
    """Every stored mockup by id (screen ids and renderings are unique over the store)."""
    return {name: mockup(sources, name)
            for name in _names(sources, "mockups", ".mockup.json")}


def truth_index(sources: Sources) -> dict[str, Any]:
    """The product-truth index, or an empty one when the store has none."""
    if not has_artifact(sources, "index.json"):
        return {}
    return stored_json(sources, "index.json", "product-truth index")


def registered(index: dict[str, Any], kind: str, component: object) -> list[dict[str, Any]]:
    """The index's artifacts of one kind and component."""
    return [item for item in index.get("artifacts") or []
            if isinstance(item, dict) and item.get("type") == kind
            and component_key(item.get("component")) == component_key(component)]


def components(sources: Sources) -> dict[str, str]:
    """Component key to id prefix, from the requirement store's index (empty without one)."""
    relative = f"{AC_ROOT}/index.yaml"
    if not (sources.workspace / relative).is_file():
        return {}
    text = stored_text(sources, relative, "requirement index")
    listed = _mapping(text, "requirement index", yaml.safe_load).get("components")
    entries = [item for item in listed if isinstance(item, dict)] if isinstance(listed, list) else []
    return {component_key(item.get("id")): str(item.get("prefix")) for item in entries}


def record_files(workspace: Path, pattern: str = "*.yaml") -> list[Path]:
    """The stored record files matching ``pattern`` (names only, nothing is read)."""
    return sorted(p for p in (workspace / AC_ROOT).rglob(pattern) if p.name != "index.yaml")


def record(sources: Sources, path: Path) -> tuple[str, dict[str, Any]]:
    """One stored record: its exact text and its content."""
    relative = path.relative_to(sources.workspace).as_posix()
    text = stored_text(sources, relative, "criterion record")
    data = _mapping(text, "criterion record", yaml.safe_load)
    if data.get("id") != path.stem:
        fail_admission(f"The criterion record does not describe {path.stem}")
    return text, data


def features(sources: Sources, component: str) -> tuple[str, list[dict[str, Any]]]:
    """A component's id prefix and its stored L0/L1 records."""
    prefix = components(sources).get(component_key(component))
    if prefix is None or not prefix.isalnum():
        fail_admission(f"Unknown component '{component}' in the requirement index")
    found = [record(sources, path)[1] for path in record_files(sources.workspace, f"{prefix}-*.yaml")]
    return prefix, [data for data in found
                    if component_key(data.get("component")) == component_key(component)
                    and data.get("level") in ("L0", "L1")]


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Dates read as text also as keys; '-' and '_' name one
#   component; stored artifacts are listed for the create-or-extend rules. (#DK-700a-5-x)
# ====================================================================
