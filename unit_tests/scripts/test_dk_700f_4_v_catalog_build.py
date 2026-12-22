"""DK-700f-4-v (build side): the build compiles each active role's ordered optional hook ids,
declared prerequisites and bounded retry options from the same template frontmatter into the
installed role_catalog.json, and reports an unknown or ill-ordered hook id at build time.

PINNED NAMES (red-first; the build emits none of these today):
  frontmatter keys  graph_hooks: [ids], graph_prerequisites: [str], graph_retry: {max_attempts: int}
  catalog entry     "hooks": [ids], "prerequisites": [str], "retry": {"max_attempts": int}
  defaults          [], [], {"max_attempts": 0}
  known hook ids    prep.load-approved-context, prenode.pin-snapshot-base,
                    postvalidator.assert-scope (phase = id prefix: prep / prenode / postvalidator);
                    declared order must be preparation, pre-node, post-validator.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BP_100K_2 = _REPO_ROOT / "unit_tests" / "build_guards" / "test_bp_100k_2.py"
_REGISTRY_PATH = _REPO_ROOT / "config" / "agent_registry.json"
_COUNTER = [0]

PREP, PRE, POST = "prep.load-approved-context", "prenode.pin-snapshot-base", "postvalidator.assert-scope"
ROLE = "business-analyst"
ANCHOR = "produces: requirement_records"


def _load_bp100k2() -> types.ModuleType:
    _COUNTER[0] += 1
    name = f"_dk700f4v_test_bp_100k_2_{_COUNTER[0]}"
    spec = importlib.util.spec_from_file_location(name, _BP_100K_2)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _build_agents(bp2: types.ModuleType, workspace: Path, pkg_root: Path) -> Path:
    snapshot = bp2._snapshot_and_clear_build_phases_cache()
    try:
        _, build_phases_mod, config_loader_mod = bp2._load_pkg_modules(pkg_root)
        config = config_loader_mod.load_config(None, workspace)
        output_root = workspace / config.get("output_root", ".leafcutter")
        build_phases_mod.build_agents(output_root, config, dry_run=False, force=True)
        return output_root
    finally:
        bp2._restore_build_phases_cache(snapshot)


def _package_with_frontmatter(tmp_path: Path, extra_lines: str):
    bp2 = _load_bp100k2()
    pkg_root = bp2._build_synthetic_full_package(tmp_path)
    template = pkg_root / "templates" / "agents" / f"{ROLE}.md"
    text = template.read_text(encoding="utf-8")
    assert ANCHOR in text, "setup sanity: unexpected business-analyst.md frontmatter shape"
    template.write_text(text.replace(ANCHOR, ANCHOR + "\n" + extra_lines, 1), encoding="utf-8")
    return bp2, pkg_root


def test_catalog_entry_carries_ordered_hooks_prerequisites_and_bounded_retry(tmp_path):
    # covers: DK-700f-4-v
    # angle: criterion
    """Frontmatter graph_* fields land in the role's catalog entry in declared order; a role
    without them keeps the empty defaults (control row)."""
    extra = (
        f"graph_hooks:\n- {PREP}\n- {PRE}\n- {POST}\n"
        "graph_prerequisites:\n- docs/acceptance-criteria\n- docs/product-truth\n"
        "graph_retry:\n  max_attempts: 2\n"
    )
    bp2, pkg_root = _package_with_frontmatter(tmp_path, extra)

    output_root = _build_agents(bp2, tmp_path, pkg_root)
    roles = json.loads((output_root / "role_catalog.json").read_text(encoding="utf-8"))["roles"]

    entry = roles[ROLE]
    assert entry["hooks"] == [PREP, PRE, POST]
    assert entry["prerequisites"] == ["docs/acceptance-criteria", "docs/product-truth"]
    assert entry["retry"] == {"max_attempts": 2}
    others = [r for r in roles if r != ROLE]
    assert others
    for role in others:
        assert roles[role]["hooks"] == [] and roles[role]["prerequisites"] == []
        assert roles[role]["retry"] == {"max_attempts": 0}


@pytest.mark.parametrize("hooks,defect", [
    ([PREP, "prenode.no-such-hook"], "unknown"),
    ([POST, PREP], "order"),
    ([PRE, PREP, POST], "order"),
])
def test_unknown_or_ill_ordered_hook_id_fails_build_naming_role_hook_and_defect(
    tmp_path, capsys, hooks, defect,
):
    # covers: DK-700f-4-v
    # angle: discrimination
    """Wrong versions: no known-id check; no order check. The build fails naming the role, the
    offending hook id and the defect, and no role_catalog.json is compiled."""
    extra = "graph_hooks:\n" + "".join(f"- {h}\n" for h in hooks)
    bp2, pkg_root = _package_with_frontmatter(tmp_path, extra)

    with pytest.raises((Exception, SystemExit)) as caught:
        _build_agents(bp2, tmp_path, pkg_root)

    seen = capsys.readouterr()
    message = (" ".join(str(a) for a in caught.value.args) + seen.out + seen.err).lower()
    assert ROLE in message
    offending = hooks[1] if defect == "unknown" else hooks[0]
    assert offending in message
    assert defect in message
    assert not (tmp_path / ".leafcutter" / "role_catalog.json").exists()

    if defect == "unknown":
        _runtime_gate_refuses_what_the_build_refused(hooks, offending)


def _runtime_gate_refuses_what_the_build_refused(hooks: list[str], offending: str) -> None:
    """Seam: the id the build refused is refused by the run-time admission gate too (wrong version
    "the gate always allows"), and the same declaration without it is admitted (control row)."""
    from kernel.standalone_agent.graph.hooks import (
        GraphConfiguration, GraphConfigurationError, TrustedHook, resolve_hooks,
    )

    right = "register-trusted-hook"
    registry = {hook_id: TrustedHook(phase=phase, func=lambda ctx: None, right=right)
                for hook_id, phase in ((PREP, "preparation"), (PRE, "pre-node"), (POST, "post-validator"))}
    admitted = resolve_hooks(GraphConfiguration(hooks=[h for h in hooks if h != offending]), registry,
                             caller_rights=[right], grant=[right])
    assert admitted == [PREP]

    raised: BaseException | None = None
    try:
        resolve_hooks(GraphConfiguration(hooks=hooks), registry, caller_rights=[right], grant=[right])
    except Exception as exc:  # noqa: BLE001 - the type is asserted below
        raised = exc
    assert isinstance(raised, GraphConfigurationError), f"the run-time gate did not refuse {offending!r}: {raised!r}"
    assert offending in str(raised)


@pytest.mark.shared_layout_reader
def test_real_build_emits_graph_configuration_in_catalog(shared_reference_layout):
    # covers: DK-700f-4-v
    # angle: reachability
    """Entry point: the real scripts/build.py deploy (the shared reference layout) writes a catalog
    whose every entry carries the three graph fields with the right shapes, and the installed
    loader accepts it."""
    from kernel.standalone_agent.catalog import load_catalog

    install_root = Path(shared_reference_layout) / ".leafcutter"
    catalog = load_catalog(install_root)

    assert catalog["roles"]
    for role, entry in catalog["roles"].items():
        assert isinstance(entry["hooks"], list) and all(isinstance(h, str) for h in entry["hooks"]), role
        assert isinstance(entry["prerequisites"], list), role
        assert all(isinstance(p, str) for p in entry["prerequisites"]), role
        retry = entry["retry"]
        assert type(retry["max_attempts"]) is int and retry["max_attempts"] >= 0, role


@pytest.mark.shared_layout_reader
def test_real_build_writes_catalog_artifact_and_reads_it_back(shared_reference_layout, monkeypatch):
    # covers: DK-700f-4-v
    # angle: real_artifact
    """Read the deployed role_catalog.json from disk and compare every role against the REAL
    source template frontmatter parsed by the real parser (not a typed literal)."""
    monkeypatch.syspath_prepend(str(_REPO_ROOT / "scripts"))
    import template_compiler  # noqa: PLC0415

    path = Path(shared_reference_layout) / ".leafcutter" / "role_catalog.json"
    assert path.is_file()
    roles = json.loads(path.read_text(encoding="utf-8"))["roles"]
    registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    compared = 0
    declared = 0
    for agent in registry["agents"]:
        if agent.get("deprecated") or agent.get("legacy_only") or agent["id"] not in roles:
            continue
        fm, _ = template_compiler.parse_frontmatter(
            (_REPO_ROOT / agent["template_path"]).read_text(encoding="utf-8"))
        entry = roles[agent["id"]]
        assert entry["hooks"] == fm.get("graph_hooks", []), agent["id"]
        assert entry["prerequisites"] == fm.get("graph_prerequisites", []), agent["id"]
        assert entry["retry"] == fm.get("graph_retry", {"max_attempts": 0}), agent["id"]
        declared += bool(fm.get("graph_hooks") or fm.get("graph_prerequisites"))
        compared += 1
    assert compared >= 1 and compared == len(roles)
    assert declared >= 1, "at least one shipped role must declare graph fields so the compile is exercised"
