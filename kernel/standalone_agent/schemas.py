"""
MODULE: kernel.standalone_agent.schemas
GOAL: Load and validate payloads against the installed, deployed schema files only — never a
    checkout-relative fallback — and name the missing or corrupt asset when one is absent.
BUSINESS CONTEXT: DK-700e-2-i (install-relative schema resolution): a relocated installation
    must resolve its own deployed schemas/agents/entrypoint; a missing or corrupt asset must
    block admission (exit 2) and name itself so the failure is diagnosable without a checkout.
ARCHITECTURE: install_root is the only base used to resolve schema and role-definition paths;
    kernel.standalone_agent.runner calls these helpers before building any invocation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from kernel.standalone_agent.errors import fail_admission

#: install_root-relative paths to the schemas this runner depends on.
SCHEMA_NAMES = {
    "cli-result": "schemas/standalone-cli-result.schema.json",
    "cli-assignment": "schemas/standalone-cli-assignment.schema.json",
    "ba-input": "schemas/standalone-ba-input.schema.json",
    "ba-output": "schemas/standalone-ba-output.schema.json",
    "ac-store": "schemas/ac_store_schema.json",
}

#: install_root-relative path to a role's shipped role definition.
ROLE_DEFINITION_TEMPLATE = "agents/{role}.md"


def _required_asset(install_root: Path, relative: str) -> Path:
    """Return the install-relative asset path, or block admission naming it as missing."""
    path = install_root / relative
    if not path.is_file() or not path.resolve().is_relative_to(install_root):
        fail_admission(f"Missing installed asset '{relative}'. No provider started.")
    return path


def load_schema(install_root: Path, name: str) -> dict[str, Any]:
    """Load one of the installed JSON schemas this runner depends on.

    Args:
        install_root: The deployed .leafcutter install root (never the source checkout).
        name: One of the keys in SCHEMA_NAMES.

    Returns:
        dict: The parsed JSON schema.

    Raises:
        AdmissionError: If the schema file is missing or not valid JSON.
    """
    relative = SCHEMA_NAMES[name]
    path = _required_asset(install_root, relative)
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(schema, dict) or schema.get("type") != "object" or not schema.get("required"):
            fail_admission(f"Invalid installed schema '{relative}'")
        jsonschema.validators.validator_for(schema).check_schema(schema)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        fail_admission(f"Installed schema '{path.name}' is unreadable or corrupt: {exc}")
    return schema


def validate_against(install_root: Path, name: str, payload: object) -> None:
    """Validate `payload` against the named installed schema, blocking admission on failure.

    Args:
        install_root: The deployed .leafcutter install root.
        name: One of the keys in SCHEMA_NAMES.
        payload: The JSON-compatible payload to validate.

    Raises:
        AdmissionError: If the schema cannot be loaded or the payload does not validate.
    """
    schema = load_schema(install_root, name)
    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        fail_admission(f"{name} validation failed: {exc.message}")


def require_role_definition(install_root: Path, role: str, *, relative: str | None = None) -> Path:
    """Return the installed role definition for `role`, or block admission naming it.

    Args:
        install_root: The deployed .leafcutter install root.
        role: The specialist role requested on the command line.
        relative: Prompt reference from the validated installed catalog. Callers
            without a catalog retain the original Claude path.

    Returns:
        Path: The installed role-definition file.

    Raises:
        AdmissionError: If the role definition is not installed.
    """
    if relative is None:
        relative = ROLE_DEFINITION_TEMPLATE.format(role=role)
    path = _required_asset(install_root, relative)
    try:
        text = path.read_text("utf-8")
    except (OSError, UnicodeError) as exc:
        fail_admission(f"Cannot read '{relative}': {exc}")
    if f"name: {role}" not in text.splitlines():
        fail_admission(f"Expected role '{role}' in '{relative}'")
    return path
