"""DK-700a-5-vii: a real build emits each role's rights declarations into the installed
catalog exactly as the role's own canonical template declares them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DECLARATIONS = ("tools", "skills", "spawn_allowlist", "pre_flight_reads", "inputs", "outputs",
                "mutates", "visibility", "signoff")


def _frontmatter(role: str) -> dict:
    text = (ROOT / "templates" / "agents" / f"{role}.md").read_text(encoding="utf-8")
    return yaml.safe_load(text.replace("\r\n", "\n").split("\n---\n", 1)[0])


def _found(node, key: str) -> list:
    """Every value stored under ``key`` anywhere inside a catalog entry."""
    if isinstance(node, list):
        return [value for item in node for value in _found(item, key)]
    if not isinstance(node, dict):
        return []
    own = [node[key]] if key in node else []
    return own + [value for item in node.values() for value in _found(item, key)]


def _normal(key: str, value):
    if key == "tools" and isinstance(value, str):
        return [t.strip() for t in value.split(",") if t.strip()]
    return value


@pytest.mark.shared_layout_reader
def test_build_emits_declaration_derived_rights_metadata_into_catalog(shared_reference_layout):
    # covers: DK-700a-5-vii
    # angle: real_artifact
    path = Path(shared_reference_layout) / ".leafcutter" / "role_catalog.json"
    roles = json.loads(path.read_text(encoding="utf-8"))["roles"]
    wrong = []
    for role in ("business-analyst", "test-writer", "python-coder"):
        declared = _frontmatter(role)
        for key in DECLARATIONS:
            if key not in declared:
                continue
            found = [_normal(key, value) for value in _found(roles[role], key)]
            expected = _normal(key, declared[key])
            if not found or any(value != expected for value in found):
                wrong.append(f"{role}.{key}")
    assert not wrong, f"catalog is missing or differs from the template declarations: {wrong}"
