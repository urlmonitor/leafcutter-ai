"""
MODULE: build_guard_source_paths
GOAL: Per-namespace SOURCE-path helpers for the tracked-source guard.
BUSINESS CONTEXT: build.py's ``_get_source_paths_for_guard`` unions one
    ``_guard_source_paths_*`` helper per source namespace; each helper mirrors
    the matching ``_manifest_*`` deploy-side helper 1:1. They were moved out
    of build.py (file-size ratchet) with their bodies unchanged and are
    re-imported there, so ``build._guard_source_paths_<name>`` keeps resolving.
    ``_guard_source_paths_core_config`` stays in build.py: unit_tests/
    test_bp_900g_8_ii.py text-matches and mutates its tuple inside build.py.
"""

from __future__ import annotations

from pathlib import Path

from build_phases import (
    AGENT_SUPPORT_SCRIPT_DIRS,
    AGENT_SUPPORT_SCRIPT_FILES,
    AC_STORE_DEPLOY_MAP,
)
from build_phases_knowledge import _manifest_knowledge_scripts, _manifest_workflow_tool_scripts


def _guard_source_paths_ac_store(package_root: Path) -> set[str]:
    """Return SOURCE paths for the ac_store deployable scripts (BP-100n-4 split).

    Derived from AC_STORE_DEPLOY_MAP's own SOURCE column (the SAME constant
    _manifest_ac_store_scripts derives the deploy-namespace side from), so
    this set and the deployable set stay 1:1 by construction —
    test_guard_source_paths_match_deployable_set enforces this. Before
    BP-900g-8 this scanned every file physically present in
    scripts/ac_store/, which is a STRICT SUPERSET of what AC_STORE_DEPLOY_MAP
    actually deploys (e.g. audit_authoring_components.py exists in source but
    is not, and should not be, deployed) — that divergence is exactly why
    _manifest_ac_store_scripts needed the same fix (BP-900g-5's fifth
    it_requirement).
    """
    source_paths: set[str] = set()
    for src_rel, _dest_name in AC_STORE_DEPLOY_MAP:
        if (package_root / src_rel).is_file():
            source_paths.add(src_rel)
    return source_paths


def _guard_source_paths_commit_guardian(package_root: Path) -> set[str]:
    """Return SOURCE paths for commit_guardian scripts (BP-100n-4 split).

    Source is under templates/scripts/commit_guardian/. Mirrors the
    commit_guardian.json addition in _manifest_commit_guardian_scripts() —
    must stay 1:1 or test_guard_source_paths_match_deployable_set fails on
    cardinality (AC BP-900g-8-ii).
    """
    source_paths: set[str] = set()
    src_cg = package_root / "templates" / "scripts" / "commit_guardian"
    if src_cg.is_dir():
        for f in src_cg.rglob("*"):
            if f.is_file() and f.suffix == ".py":
                source_paths.add(
                    f"templates/scripts/commit_guardian/{f.relative_to(src_cg).as_posix()}"
                )
        if (src_cg / "commit_guardian.json").is_file():
            source_paths.add("templates/scripts/commit_guardian/commit_guardian.json")
    return source_paths


def _guard_source_paths_feedback(package_root: Path) -> set[str]:
    """Return SOURCE paths for feedback scripts (BP-100n-4 split).

    Source is under templates/scripts/feedback/.
    _manifest_feedback_scripts raises RuntimeError when the dir is
    absent/empty so we re-implement the scan here to use the source path
    directly.

    Raises:
        RuntimeError: When ``templates/scripts/feedback/`` is absent or empty
            (propagated from ``_manifest_feedback_scripts``).
    """
    source_paths: set[str] = set()
    src_fb = package_root / "templates" / "scripts" / "feedback"
    if src_fb.is_dir():
        for f in src_fb.iterdir():
            if f.is_file() and f.suffix == ".py":
                source_paths.add(f"templates/scripts/feedback/{f.name}")
    # Mirror the RuntimeError from _manifest_feedback_scripts for consistency.
    if not any(p.startswith("templates/scripts/feedback/") for p in source_paths):
        raise RuntimeError(  # noqa: TRY003
            f"_get_source_paths_for_guard: tracked source directory "
            f"'{src_fb}' is absent or contains no .py files. "
            "Restore templates/scripts/feedback/ from git history."
        )
    return source_paths


def _guard_source_paths_doc_compliance(package_root: Path) -> set[str]:
    """Return SOURCE paths for doc-compliance scripts (BP-100n-4 split).

    Source is templates/doc-compliance/, deployed to
    scripts/doc_compliance/. Paired with _manifest_doc_compliance_scripts —
    test_guard_source_paths_match_deployable_set asserts equal cardinality,
    and it caught this pair being added to only one side (KI-BP-023).
    """
    source_paths: set[str] = set()
    src_dc = package_root / "templates" / "doc-compliance"
    if src_dc.is_dir():
        for f in src_dc.rglob("*.py"):
            if f.is_file():
                source_paths.add(
                    f"templates/doc-compliance/{f.relative_to(src_dc).as_posix()}"
                )
        if (src_dc / "doc_compliance.json").is_file():
            source_paths.add("templates/doc-compliance/doc_compliance.json")
    return source_paths


def _guard_source_paths_sync_platforms(package_root: Path) -> set[str]:
    """Return SOURCE paths for sync_platforms scripts (BP-100n-4 split).

    Source is templates/scripts/sync_platforms/, deployed to
    scripts/sync_platforms/. Paired with _manifest_sync_platforms_scripts.
    """
    source_paths: set[str] = set()
    src_sp = package_root / "templates" / "scripts" / "sync_platforms"
    if src_sp.is_dir():
        for f in src_sp.rglob("*.py"):
            if f.is_file():
                source_paths.add(
                    f"templates/scripts/sync_platforms/{f.relative_to(src_sp).as_posix()}"
                )
    return source_paths


def _guard_source_paths_workflow_tools(package_root: Path) -> set[str]:
    """Return SOURCE paths for workflow-tool scripts (BP-100n-4 split).

    Source namespace equals deploy namespace. Delegates to
    _manifest_workflow_tool_scripts (build_phases_knowledge.py), already
    imported above, instead of re-listing the identical script-name tuple a
    second time here -- the two functions computed the exact same set from
    the exact same rule (KM-KGS-100a-3-xi: a duplicated tuple would need a
    second edit for every future workflow-tool script addition, and this
    file is already over its GE-127b-1 check-file-size ratchet limit with
    zero growth budget). (#TICKETLESS reason=km-kgs-100a-3-xi-fastlane)
    """
    return _manifest_workflow_tool_scripts(package_root)


def _guard_source_paths_knowledge(package_root: Path) -> set[str]:
    """Return SOURCE paths for knowledge scripts (BP-100n-4 split).

    Source namespace equals deploy namespace. Delegates to
    _manifest_knowledge_scripts (build_phases_knowledge.py), already
    imported above, instead of re-listing the identical script-name tuple a
    second time here -- this file is already over its GE-127b-1
    check-file-size ratchet limit with zero growth budget (see the identical
    reasoning on _guard_source_paths_workflow_tools just above), so a new
    scripts/knowledge/*.py module (e.g. INF-700a-2's harvest_status.py) is
    registered once, in _manifest_knowledge_scripts's own tuple, and read
    from here rather than needing a second edit in this file too.
    test_guard_source_paths_match_deployable_set still asserts the two sets
    are 1:1 -- trivially true now that this IS that set.
    """
    return _manifest_knowledge_scripts(package_root)


def _guard_source_paths_build_orchestration(package_root: Path) -> set[str]:
    """Return SOURCE paths for build_orchestration scripts (BP-100n-4 split).

    Source namespace equals deploy namespace. Must stay in lockstep with
    _manifest_build_orchestration_scripts — test_guard_source_paths_match_
    deployable_set asserts the two sets are 1:1.
    """
    source_paths: set[str] = set()
    bo_src = package_root / "scripts" / "build_orchestration"
    if bo_src.is_dir():
        for f in bo_src.glob("*.py"):
            if f.is_file():
                source_paths.add(f"scripts/build_orchestration/{f.name}")
    # BO-3500a-1: lockstep with _manifest_build_orchestration_scripts' roster entry.
    if (package_root / "config" / "fast_lane_roster.json").is_file():
        source_paths.add("config/fast_lane_roster.json")
    return source_paths


def _guard_source_paths_agent_support(package_root: Path) -> set[str]:
    """Return SOURCE paths for agent-support scripts (BP-100n-4 split).

    Source namespace equals deploy namespace. Derived from the same spec as
    _manifest_agent_support_scripts so the two stay 1:1
    (test_guard_source_paths_match_deployable_set asserts equal cardinality).
    """
    source_paths: set[str] = set()
    for dir_name in AGENT_SUPPORT_SCRIPT_DIRS:
        src_dir = package_root / "scripts" / dir_name
        if src_dir.is_dir():
            for f in src_dir.rglob("*.py"):
                if f.is_file():
                    source_paths.add(
                        f"scripts/{f.relative_to(package_root / 'scripts').as_posix()}"
                    )
    for file_name in AGENT_SUPPORT_SCRIPT_FILES:
        if (package_root / "scripts" / file_name).is_file():
            source_paths.add(f"scripts/{file_name}")
    return source_paths


def _guard_source_paths_ac_mode_detection(package_root: Path) -> set[str]:
    """Return SOURCE paths for goal_to_epic.py / build_ac_mode_detection.py.

    (BP-100n-4 split.) Source is scripts/<name>, but build_ac_store deploys
    them to scripts/ac_store/<name>. The deploy-namespace counterparts are
    added in _get_source_deployable_scripts; both must be registered or
    test_guard_source_paths_match_deployable_set fails on cardinality.
    """
    source_paths: set[str] = set()
    for fname in ("goal_to_epic.py", "build_ac_mode_detection.py"):
        if (package_root / "scripts" / fname).is_file():
            source_paths.add(f"scripts/{fname}")
    return source_paths


def _guard_source_paths_release(package_root: Path) -> set[str]:
    """Return SOURCE paths for scripts/release/check_changelog_presence.py.

    (BP-100n-4 split.) Source namespace equals deploy namespace (see the
    matching block in _get_source_deployable_scripts) -- must be registered
    here too or test_guard_source_paths_match_deployable_set fails on
    cardinality.
    """
    source_paths: set[str] = set()
    if (package_root / "scripts" / "release" / "check_changelog_presence.py").is_file():
        source_paths.add("scripts/release/check_changelog_presence.py")
    return source_paths
