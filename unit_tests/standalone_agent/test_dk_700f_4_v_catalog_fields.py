"""DK-700f-4-v (runtime side): the generic factory configures a role's graph from the installed
catalog fields (hooks / prerequisites / retry) with no per-role code, and the catalog stays
additive (a role without graph fields gets empty defaults and still loads).
Red-first: graph.py does not exist and the build does not emit the fields yet."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ._graph_support import (
    ALL_RIGHTS, POST, PRE, PREP, hook_registry, install_root,
)

pytestmark = pytest.mark.shared_layout_reader

REPO = Path(__file__).resolve().parents[2]


def _install_with_catalog(shared_reference_layout, tmp_path, edit) -> Path:
    """A copy of the real deployed install whose catalog is the real one, edited by ``edit``."""
    copy = tmp_path / "install copy" / ".leafcutter"
    shutil.copytree(install_root(shared_reference_layout), copy)
    path = copy / "role_catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    edit(catalog["roles"])
    path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return copy


def test_graph_factory_configures_role_from_catalog_fields(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-v
    # angle: criterion
    """Different roles with different catalog hooks/prerequisites/retry yield graphs configured
    from exactly those fields via the one factory, config=None; a catalog edit alone changes the
    graph (no per-role code to touch)."""
    from kernel.standalone_agent.graph.factory import build_specialist_graph

    def edit(roles):
        roles["business-analyst"].update(hooks=[PREP, PRE, POST], prerequisites=["docs/product-truth"],
                                         retry={"max_attempts": 2})
        other = sorted(r for r in roles if r != "business-analyst")[0]
        roles[other].update(hooks=[PRE], prerequisites=[], retry={"max_attempts": 1})
        edit.other = other

    root = _install_with_catalog(shared_reference_layout, tmp_path, edit)

    def build(role):
        return build_specialist_graph(role, install_root=root, registry=hook_registry([]),
                                      caller_rights=frozenset(ALL_RIGHTS), grant=frozenset(ALL_RIGHTS))

    ba, other = build("business-analyst"), build(edit.other)
    assert ba.hooks == [PREP, PRE, POST] and ba.prerequisites == ["docs/product-truth"]
    assert ba.retry == {"max_attempts": 2}
    assert other.hooks == [PRE] and other.prerequisites == [] and other.retry == {"max_attempts": 1}
    assert type(ba) is type(other) and list(ba.node_names) == list(other.node_names)

    plain = _install_with_catalog(shared_reference_layout, tmp_path / "plain",
                                  lambda roles: roles["business-analyst"].update(hooks=[]))
    assert build_specialist_graph("business-analyst", install_root=plain, registry={},
                                  caller_rights=frozenset(ALL_RIGHTS), grant=frozenset(ALL_RIGHTS)).hooks == []


def test_role_without_graph_frontmatter_compiles_to_defaults_and_load_catalog_still_works(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-v
    # angle: criterion
    """A real role whose template declares no graph_* keys compiles to the empty defaults, the
    installed loader accepts the manifest, and an older manifest without the fields (fields
    stripped from the real one) still loads and configures a zero-hook graph."""
    from kernel.standalone_agent.catalog import load_catalog
    from kernel.standalone_agent.graph.factory import build_specialist_graph

    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    import template_compiler  # noqa: PLC0415

    root = install_root(shared_reference_layout)
    catalog = load_catalog(root)
    registry = json.loads((REPO / "config" / "agent_registry.json").read_text(encoding="utf-8"))
    plain_roles = []
    for agent in registry["agents"]:
        if agent["id"] in catalog["roles"]:
            fm, _ = template_compiler.parse_frontmatter((REPO / agent["template_path"]).read_text(encoding="utf-8"))
            if not any(k in fm for k in ("graph_hooks", "graph_prerequisites", "graph_retry")):
                plain_roles.append(agent["id"])
    assert plain_roles, "setup sanity: some shipped role declares no graph frontmatter"
    for role in plain_roles:
        entry = catalog["roles"][role]
        assert entry["hooks"] == [] and entry["prerequisites"] == [] and entry["retry"] == {"max_attempts": 0}

    def strip(roles):
        for entry in roles.values():
            for key in ("hooks", "prerequisites", "retry"):
                entry.pop(key, None)

    older = _install_with_catalog(shared_reference_layout, tmp_path, strip)
    assert "hooks" not in load_catalog(older)["roles"]["business-analyst"]
    graph = build_specialist_graph("business-analyst", install_root=older, registry={},
                                   caller_rights=frozenset(ALL_RIGHTS), grant=frozenset(ALL_RIGHTS))
    assert graph.hooks == [] and graph.prerequisites == []
