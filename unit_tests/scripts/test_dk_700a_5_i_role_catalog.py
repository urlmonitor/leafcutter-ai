"""
MODULE: unit_tests/scripts/test_dk_700a_5_i_role_catalog.py
GOAL: DK-700a-5-i -- the build's agents/skills phase must read each active role's full
    canonical template self-description and frontmatter BEFORE the platform-header filter
    (``template_compiler._build_output_header``) strips it, and emit a versioned,
    machine-readable role-catalog manifest -- one entry per active registry role, with
    install-relative references to that role's compiled prompt and output contract -- derived
    automatically from the existing template + registry sources the build already reads, never
    a second, hand-authored role list. Adding the phase must not regress the existing Claude,
    Gemini or agent-card build outputs.
BUSINESS CONTEXT: see
    docs/acceptance-criteria/decision-kernel/DK-700-standalone-agent-execution/DK-700a-5-i.yaml
    (test_spec entries: test_catalog_phase_reads_frontmatter_before_header_filter,
    test_role_catalog_manifest_written_with_one_entry_per_active_role,
    test_catalog_has_no_second_hand_authored_role_list,
    test_existing_claude_gemini_and_agent_card_outputs_are_unaffected -- the fifth entry,
    test_launcher_discovers_catalog_entries_generically, is added to
    unit_tests/standalone_agent/test_standalone_agent_cli.py per its own
    ``convention_test_file``).
ARCHITECTURE: Tests 1 and 3 below exercise ``scripts/build_phases_agents_skills.build_agents``
    directly, in isolation, against a synthetic full-package copy -- reusing (never editing)
    the proven harness helpers already defined in
    ``unit_tests/build_guards/test_bp_100k_2.py`` (``_build_synthetic_full_package``,
    ``_load_pkg_modules``, the bare-``build_phases``-name ``sys.modules`` isolation), exactly
    as ``unit_tests/build_guards/test_bp_100n_3.py`` already does. Tests 2 and 5 exercise a
    REAL ``python scripts/build.py --target-dir ...`` deploy via the shared, session-scoped
    reference layout (CLAUDE.md: "Tests must not spawn their own build.py") and inspect the
    on-disk result. No test in this file spawns its own ``build.py`` subprocess.
RED BASELINE (as of this writing): ``scripts/build_phases_agents_skills.py`` emits no
    role-catalog manifest at all. Tests 1 and 3 fail reading a manifest that was never
    written (``FileNotFoundError``); tests 2 and 5 fail their own explicit
    ``catalog_path.is_file()`` assertion.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import types
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TEST_BP_100K_2_PATH = _REPO_ROOT / "unit_tests" / "build_guards" / "test_bp_100k_2.py"
_REGISTRY_PATH = _REPO_ROOT / "config" / "agent_registry.json"

_UNIQUE_COUNTER = [0]


def _load_bp100k2_module() -> types.ModuleType:
    """Load ``unit_tests/build_guards/test_bp_100k_2.py`` fresh, by file path.

    Mirrors ``unit_tests/build_guards/test_bp_100n_3.py``'s own
    ``_load_bp100k2_module`` -- the already-proven, isolated way to reuse that
    file's synthetic-full-package harness without importing it as a bare test
    module (which pytest would then try to collect a second time under a second
    name) and without ever editing it. DO NOT EDIT test_bp_100k_2.py.
    """
    _UNIQUE_COUNTER[0] += 1
    unique_name = f"_dk700a5i_test_bp_100k_2_{_UNIQUE_COUNTER[0]}"
    spec = importlib.util.spec_from_file_location(unique_name, _TEST_BP_100K_2_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(_TEST_BP_100K_2_PATH.as_posix())
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = module
    spec.loader.exec_module(module)
    return module


def _isolated_build_agents(bp2: types.ModuleType, workspace: Path, pkg_root: Path) -> Path:
    """Run the REAL ``build_agents()`` phase against ``pkg_root``, isolated.

    Snapshots and clears the bare ``build_phases``/``build_phases_*`` sys.modules
    cache for the duration of the call (see ``test_bp_100k_2._isolate_build_phases_family``
    for why this boundary must span the whole phase call, not just the module load),
    then restores it -- so this test's synthetic copy is the one every deferred
    ``import build_phases as _bp`` resolves to, and a later, unrelated test's bare
    import is unaffected.

    Returns:
        The absolute output_root (``<workspace>/.leafcutter`` by default) build_agents
        wrote into.
    """
    snapshot = bp2._snapshot_and_clear_build_phases_cache()
    try:
        _, build_phases_mod, config_loader_mod = bp2._load_pkg_modules(pkg_root)
        config = config_loader_mod.load_config(None, workspace)
        output_root = workspace / config.get("output_root", ".leafcutter")
        build_phases_mod.build_agents(output_root, config, dry_run=False, force=True)
        return output_root
    finally:
        bp2._restore_build_phases_cache(snapshot)


def test_catalog_phase_reads_frontmatter_before_header_filter(tmp_path):
    # covers: DK-700a-5-i
    # angle: criterion
    """The build reads each role's FULL canonical frontmatter before the
    platform-header filter (``_build_output_header``) strips it, and the
    catalog is built from that full dict -- not a parallel compile path, and
    not by scraping the already-filtered, deployed prompt text back out.

    Decisive probe: set business-analyst's ``produces`` frontmatter field (a
    key ``_build_output_header`` always strips -- it keeps only
    name/description/model/tools/memory) to a unique sentinel. The generated
    catalog entry for 'business-analyst' must carry that exact sentinel value,
    while the deployed, header-filtered prompt text must NOT contain it at
    all -- proving the catalog read the pre-filter frontmatter dict directly.
    """
    bp2 = _load_bp100k2_module()
    pkg_root = bp2._build_synthetic_full_package(tmp_path)

    template_path = pkg_root / "templates" / "agents" / "business-analyst.md"
    text = template_path.read_text(encoding="utf-8")
    assert "produces: requirement_records" in text, (
        "setup sanity: unexpected business-analyst.md frontmatter shape"
    )
    sentinel = "catalog_probe_marker_dk700a5i"
    mutated = text.replace("produces: requirement_records", f"produces: {sentinel}")
    assert mutated != text
    template_path.write_text(mutated, encoding="utf-8")

    output_root = _isolated_build_agents(bp2, tmp_path, pkg_root)

    catalog_path = output_root / "role_catalog.json"
    assert catalog_path.is_file(), (
        f"expected a role-catalog manifest at {catalog_path} after build_agents() -- "
        "scripts/build_phases_agents_skills.py must emit one entry per active role from "
        "each role's own parsed frontmatter (template_compiler.parse_frontmatter), not a "
        "parallel compile path."
    )
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry = catalog.get("roles", {}).get("business-analyst")
    assert entry is not None, "catalog must hold a 'business-analyst' entry"
    assert entry.get("produces") == sentinel, (
        "the catalog entry must carry the role's own full frontmatter 'produces' value "
        f"({sentinel!r}), got {entry.get('produces')!r} -- it must read parse_frontmatter's "
        "full dict directly, not re-derive the value from the header-filtered compiled output."
    )

    # Control: the sentinel must be ABSENT from the deployed, header-filtered prompt.
    # If it appeared there too, the catalog could have been built by scraping the
    # already-compiled output instead of genuinely reading the pre-filter frontmatter.
    deployed_text = (output_root / "agents" / "business-analyst.md").read_text(encoding="utf-8")
    assert sentinel not in deployed_text, (
        "the sentinel leaked into the deployed, header-filtered prompt -- "
        "_build_output_header is expected to strip 'produces' entirely"
    )


@pytest.mark.shared_layout_reader
def test_role_catalog_manifest_written_with_one_entry_per_active_role(shared_reference_layout):
    # covers: DK-700a-5-i
    # angle: real_artifact
    """After a REAL build, the installed role-catalog manifest on disk holds exactly
    one entry per active registry role (neither deprecated nor legacy-only), each with install-relative
    references to that role's compiled prompt and output contract."""
    layout = Path(shared_reference_layout)
    install_root = layout / ".leafcutter"

    catalog_path = install_root / "role_catalog.json"
    assert catalog_path.is_file(), (
        f"expected a generated role-catalog manifest at {catalog_path} after a real build"
    )
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert catalog.get("version"), "the manifest must declare a version"
    from kernel.standalone_agent.catalog import load_catalog  # noqa: PLC0415

    assert load_catalog(install_root) == catalog

    roles = catalog.get("roles")
    assert isinstance(roles, dict) and roles, "catalog must hold a non-empty 'roles' mapping"

    registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    active_ids = {
        a["id"] for a in registry["agents"] if not a.get("deprecated") and not a.get("legacy_only")
    }
    assert active_ids, "setup sanity: the real registry must declare at least one active role"

    assert set(roles) == active_ids, (
        f"catalog roles {sorted(set(roles) - active_ids)} are extra and "
        f"{sorted(active_ids - set(roles))} are missing -- the manifest must hold exactly "
        "one entry per active registry role, no fewer, no extra"
    )

    for role_id, entry in roles.items():
        prompt_ref = entry.get("compiled_prompt")
        assert isinstance(prompt_ref, str) and prompt_ref, (
            f"{role_id}: missing an install-relative 'compiled_prompt' reference"
        )
        assert not Path(prompt_ref).is_absolute() and ".." not in Path(prompt_ref).parts, (
            f"{role_id}: compiled_prompt must be install-relative, got {prompt_ref!r}"
        )
        assert (install_root / prompt_ref).is_file(), (
            f"{role_id}: compiled_prompt {prompt_ref!r} does not resolve under the install root"
        )
        contract_ref = entry.get("output_contract")
        assert (install_root / prompt_ref).stem == role_id
        assert contract_ref == f"role_catalog.json#/roles/{role_id}/contract"
        contract = roles[role_id]["contract"]
        assert contract["outputs"] or contract["produces"], role_id
        assert contract["produces"] == entry["produces"]
        assert isinstance(contract["mutates"], list)


def test_catalog_has_no_second_hand_authored_role_list(tmp_path):
    # covers: DK-700a-5-i
    # angle: criterion
    """The catalog is produced only by the build, never hand-authored, so no second
    author-maintained list of roles exists.

    Part A: the manifest's own filename must never be a committed source file --
    only ever build OUTPUT, never checked into the package source tree.

    Part B (decisive): adding a brand-new role through the SAME two sources the
    build already reads for every other role -- a template file plus a matching,
    non-deprecated registry entry -- must make it appear in the generated catalog
    automatically. No separate, catalog-specific list needs a manual edit for a new
    role to be catalogued.
    """
    for source_dir in ("templates", "config", "scripts"):
        hits = sorted(str(p) for p in (_REPO_ROOT / source_dir).rglob("role_catalog.json"))
        assert hits == [], (
            f"found a committed 'role_catalog.json' under {source_dir}/: {hits} -- the role "
            "catalog must be produced only by the build, never hand-authored"
        )

    bp2 = _load_bp100k2_module()
    pkg_root = bp2._build_synthetic_full_package(tmp_path)

    probe_id = "zzz-test-probe-role"
    base_template = pkg_root / "templates" / "agents" / "find-structural-smells.md"
    probe_text = base_template.read_text(encoding="utf-8").replace("find-structural-smells", probe_id)
    assert probe_id in probe_text, "setup sanity: the clone must carry the probe id"
    (pkg_root / "templates" / "agents" / f"{probe_id}.md").write_text(probe_text, encoding="utf-8")

    registry_path = pkg_root / "config" / "agent_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    base_entry = next(a for a in registry["agents"] if a["id"] == "find-structural-smells")
    probe_entry = {
        **base_entry,
        "id": probe_id,
        "name": "Zzz Test Probe Role",
        "template_path": f"templates/agents/{probe_id}.md",
    }
    registry["agents"].append(probe_entry)
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    output_root = _isolated_build_agents(bp2, tmp_path, pkg_root)
    catalog = json.loads((output_root / "role_catalog.json").read_text(encoding="utf-8"))
    assert probe_id in catalog.get("roles", {}), (
        f"adding {probe_id!r} via a template file + a registry entry -- the same two sources "
        "the build already reads for every other role -- must be sufficient for it to appear "
        "in the generated catalog; no second, separately-maintained role list may need a "
        "manual update for a new role to be catalogued"
    )


@pytest.mark.shared_layout_reader
def test_existing_claude_gemini_and_agent_card_outputs_are_unaffected(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700a-5-i
    # angle: real_artifact
    """After the catalog phase runs as part of a real build, the deployed Claude agent
    definitions, Gemini agent definitions and agent cards still match their pre-existing
    content.

    The header comparison below is recomputed from ``template_compiler.parse_frontmatter``
    + ``_build_output_header`` directly against the REAL source templates -- both are pure
    functions of the frontmatter alone, with no config interpolation, so this oracle needs
    no knowledge of the config actually used for the shared build.
    """
    layout = Path(shared_reference_layout)
    install_root = layout / ".leafcutter"

    assert (install_root / "role_catalog.json").is_file(), (
        "the catalog phase must have run as part of this real build"
    )

    monkeypatch.syspath_prepend(str(_REPO_ROOT / "scripts"))
    import template_compiler  # noqa: PLC0415  # real source module, deliberately late-imported

    registry = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    active = [a for a in registry["agents"] if not a.get("deprecated")]
    assert active, "setup sanity: the real registry must declare at least one active role"

    checked = 0
    for agent in active:
        template_path = _REPO_ROOT / agent["template_path"]
        if not template_path.is_file():
            continue
        fm, _ = template_compiler.parse_frontmatter(template_path.read_text(encoding="utf-8"))
        expected_header = template_compiler._build_output_header(fm)

        deployed_claude = install_root / "agents" / template_path.name
        assert deployed_claude.is_file(), f"missing deployed Claude agent def for {agent['id']}"
        deployed_claude_text = deployed_claude.read_text(encoding="utf-8")
        if expected_header:
            assert deployed_claude_text.startswith(expected_header), (
                f"deployed Claude agent definition for {agent['id']} no longer starts with "
                "the header recomputed straight from its own source frontmatter -- the "
                "catalog phase must not mutate the existing compiled prompt"
            )

        deployed_gemini = install_root / "gemini" / "agents" / template_path.name
        if deployed_gemini.is_file():
            assert deployed_gemini.read_text(encoding="utf-8") == deployed_claude_text, (
                f"deployed Gemini agent definition for {agent['id']} diverged from the "
                "deployed Claude agent definition -- build_agents() writes the identical "
                "compiled text to every active platform"
            )
        checked += 1

    assert checked >= 1, "setup sanity: must have checked at least one real agent template"

    # An output-only install has no canonical template tree. Card generation
    # belongs to a self-hosting checkout, where the target owns the templates.
    # Exercise both layouts without introducing consumer-side documentation.
    from generate_agent_cards import build_agent_cards  # noqa: PLC0415

    assert not (layout / "docs" / "agents" / "cards").exists()
    shutil.copytree(_REPO_ROOT / "templates" / "agents", tmp_path / "templates" / "agents")
    (tmp_path / "config").mkdir()
    shutil.copyfile(_REGISTRY_PATH, tmp_path / "config" / "agent_registry.json")
    assert build_agent_cards(tmp_path, {}, dry_run=False, force=True) > 0
    cards_dir = tmp_path / "docs" / "agents" / "cards"
    assert cards_dir.is_dir(), f"expected an agent-cards directory at {cards_dir}"
    card_files = {p.name[: -len(".card.md")] for p in cards_dir.glob("*.card.md")}
    missing_cards = {a["id"] for a in active} - card_files
    assert not missing_cards, (
        f"agent card(s) missing after the catalog phase ran: {sorted(missing_cards)}"
    )
