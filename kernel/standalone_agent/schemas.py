"""
MODULE: kernel.standalone_agent.schemas
GOAL: Load and validate payloads against the installed, deployed schema files only — never a
    checkout-relative fallback — and name the missing or corrupt asset when one is absent.
BUSINESS CONTEXT: DK-700e-2-i (install-relative schema resolution): a relocated installation
    must resolve its own deployed schemas/agents/entrypoint; a missing or corrupt asset must
    block admission (exit 2) and name itself so the failure is diagnosable without a checkout.
    DK-900d-1-ii lets a business-analyst assignment name no flow at all.
    BO-3500e-4: a build run takes every id the requirement store takes.
ARCHITECTURE: install_root is the only base used to resolve schema and role-definition paths;
    kernel.standalone_agent.runner calls these helpers before building any invocation.
"""

# criterion: BO-3500e-4
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from kernel.standalone_agent.errors import fail_admission

#: install_root-relative paths to the schemas this runner depends on.
SCHEMA_NAMES = {
    "cli-result": "schemas/standalone-cli-result.schema.json",
    "cli-assignment": "schemas/standalone-cli-assignment.schema.json",
    "ba-input": "schemas/standalone-ba-input.schema.json",
    "ba-output": "schemas/standalone-ba-output.schema.json",
    "build-assignment": "schemas/standalone-build-assignment.schema.json",
    "build-input": "schemas/standalone-build-input.schema.json",
    "testwriter-output": "schemas/standalone-testwriter-output.schema.json",
    "coder-output": "schemas/standalone-coder-output.schema.json",
    "ac-store": "schemas/ac_store_schema.json",
    "planning-assignment": "schemas/standalone-planning-assignment.schema.json",
    "planning-input": "schemas/standalone-planning-input.schema.json",
    "planning-output": "schemas/standalone-planning-output.schema.json",
    "planning-handoff": "schemas/standalone-planning-handoff.schema.json",
    "review-assignment": "schemas/standalone-review-assignment.schema.json",
    "review-input": "schemas/standalone-review-input.schema.json",
    "review-verdict": "schemas/standalone-review-verdict.schema.json",
    "wrong-version-reply": "schemas/standalone-wrong-version-reply.schema.json",
    **{name: f"docs/product-truth/schemas/{name}.schema.json" for name in (
        "ac-triage-output", "pt-classifier-output", "design-prepass-report", "flow",
        "mock-data", "mockup")},
}

#: install_root-relative path to a role's shipped role definition.
ROLE_DEFINITION_TEMPLATE = "agents/{role}.md"

#: The three fields that name a flow; an assignment holds all of them or none.
FLOW_FIELDS = ("flow", "nodes", "mock_data")

#: The schemas whose flow fields may be absent together.
_FLOWLESS_NAMES = ("cli-assignment", "ba-input")

#: The schemas whose requirement id also takes the form of the requirement store's id.
_STORE_ID_NAMES = ("build-assignment", "build-input")


def _required_asset(install_root: Path, relative: str) -> Path:
    """Return the install-relative asset path, or block admission naming it as missing."""
    path = install_root / relative
    if not path.is_file() or not path.resolve().is_relative_to(install_root):
        fail_admission(f"Missing installed asset '{relative}'. No provider started.")
    return path


def _widen_ac_pattern(install_root: Path, schema: dict[str, Any]) -> None:
    """Let the schema's `ac` also take every id the installed ac-store schema takes."""
    store = load_schema(install_root, "ac-store")
    store_pattern = store.get("properties", {}).get("id", {}).get("pattern")
    ac = schema.get("properties", {}).get("ac")
    if not isinstance(store_pattern, str) or not isinstance(ac, dict) or "pattern" not in ac:
        fail_admission("Installed schemas lack the requirement id pattern. No provider started.")
    ac["pattern"] = f"(?:{ac['pattern']})|(?:{store_pattern})"


def load_schema(install_root: Path, name: str) -> dict[str, Any]:
    """Load one of the installed JSON schemas this runner depends on.

    For the build assignment and the build input, the pattern of `ac` also takes the
    id form of the installed requirement store schema.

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
    if name in _STORE_ID_NAMES:
        _widen_ac_pattern(install_root, schema)
    return schema


def _without_flow(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the schema that neither requires nor allows the three flow fields."""
    flowless = copy.deepcopy(schema)
    flowless["required"] = [key for key in schema.get("required", []) if key not in FLOW_FIELDS]
    if not flowless["required"]:
        del flowless["required"]
    properties = schema.get("properties")
    if isinstance(properties, dict):
        flowless["properties"] = {k: v for k, v in properties.items() if k not in FLOW_FIELDS}
    return flowless


def validate_against(install_root: Path, name: str, payload: object) -> None:
    """Validate `payload` against the named installed schema, blocking admission on failure.

    For 'cli-assignment' and 'ba-input', a dict that holds none of FLOW_FIELDS is checked
    against the installed schema without those fields; with one or two of them present the
    unchanged schema applies and refuses.

    Args:
        install_root: The deployed .leafcutter install root.
        name: One of the keys in SCHEMA_NAMES.
        payload: The JSON-compatible payload to validate.

    Raises:
        AdmissionError: If the schema cannot be loaded or the payload does not validate.
    """
    schema = load_schema(install_root, name)
    if (name in _FLOWLESS_NAMES and isinstance(payload, dict)
            and not any(key in payload for key in FLOW_FIELDS)):
        schema = _without_flow(schema)
    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        fail_admission(f"{name} validation failed: {exc.message}")
    except RecursionError:
        fail_admission(f"{name} validation failed: nested too deeply")


def load_role_definition(install_root: Path, role: str, *, relative: str | None = None) -> str:
    """Return the installed role definition's own text for `role`, or block admission naming it.

    The returned text is the role's raw, installed instructions — including its
    frontmatter — exactly as shipped. A live provider (kernel.standalone_agent.ba.claude)
    splits off the frontmatter itself; callers that only need to confirm the role is
    installed may discard the text.

    Args:
        install_root: The deployed .leafcutter install root.
        role: The specialist role requested on the command line.
        relative: Prompt reference from the validated installed catalog. Callers
            without a catalog retain the original Claude path.

    Returns:
        str: The installed role-definition file's text.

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
    # A role name in a worked example cannot establish the prompt's identity.
    header, separator, _ = text.partition("\n---\n")
    if not separator or not header.startswith("---\n"):
        fail_admission(f"Invalid role frontmatter in '{relative}'")
    try:
        metadata = yaml.safe_load(header)
    except (yaml.YAMLError, ValueError, RecursionError):
        fail_admission(f"Invalid role frontmatter in '{relative}'")
    if not isinstance(metadata, dict) or metadata.get("name") != role:
        fail_admission(f"Expected role '{role}' in '{relative}'")
    return text


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Added the review roles' schemas. (#DK-700a-5)
# - 2026-12-24 21:00 [python-coder]: Added the planning roles' schemas. (#DK-700a-5-x)
# - 2026-12-21 [python-coder]: Renamed require_role_definition to
#   load_role_definition and changed its return to the role's own raw
#   text instead of a Path — a live Claude Code run needs the actual
#   installed instructions, not just confirmation they exist. Identity
#   is now checked by parsing the frontmatter's own `name:` field rather
#   than scanning every line, so a role name appearing in a worked
#   example inside the body can never masquerade as the frontmatter.
#   (#DK-700a-2-ii)
# - 2026-12-28 [python-coder]: FLOW_FIELDS, and validate_against derives the flow-less contract
#   of cli-assignment and ba-input from the installed schema. (#DK-900d-1-ii)
# - 2026-12-30 [python-coder]: The `ac` pattern of the build assignment and input also takes
#   the id pattern of the ac-store schema, written down once there. (#BO-3500e-4)
# ====================================================================
