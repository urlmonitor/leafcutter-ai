"""
MODULE: build_phases_standalone_agent
GOAL: Install the standalone agent command in the consumer's private output root.
BUSINESS CONTEXT: DK-700e-1 requires a movable install with no graph service.
ARCHITECTURE: Deploy the contracts and standalone packages, their schemas and launchers.
    The existing agent phase owns the compiled business analyst definition. The run list and
    status files are listed one by one, so a missing one fails the build by name.
"""
# criterion: DK-900d-2-vi
from __future__ import annotations

import shutil
import stat
from pathlib import Path
from typing import Any

# Explicit entry points ensure a missing package cannot turn into a successful empty glob.
_REQUIRED = {
    "kernel/standalone_agent/effective_rights.py",
    *(f"kernel/standalone_agent/families/{name}.py" for name in (
        "__init__", "admitted", "profiles", "ba_family", "build_family", "build_checks",
        "build_authors", "build_case", "build_demands", "build_pages", "build_paths",
        "declared_files", "sources")),
    *(f"kernel/standalone_agent/families/planning/{name}.py" for name in (
        "__init__", "authors", "case", "decisions", "design", "design_fields/__init__",
        "design_fields/answer", "design_fields/folder_room", "design_fields/record_text",
        "enrich_answer", "existing", "family", "guard",
        "handoff", "records", "store", "truth", "truth_checks", "truth_validator",
        "validators")),
    *(f"kernel/standalone_agent/families/review/{name}.py" for name in (
        "__init__", "breaker", "change", "checklist", "common", "finding", "reviewer", "wrong_version_check")),
    # What the product-truth model contracts import, so none is resolved outside the install.
    *(f"kernel/memory/{name}.py" for name in (
        "__init__", "index", "models", "port", "record_sections")),
    *(f"kernel/providers/{name}.py" for name in ("__init__", "base", "fakes")),
    *(f"knowledge/{name}.py" for name in (
        "__init__", "answer_models", "contracts", "errors", "query_models")),
    "kernel/observability/deny_globs.py",
    # The product-truth validators the planning checks run (DK-700a-5-x).
    "docs/product-truth/scripts/product_truth_checks.py",
    "docs/product-truth/scripts/product_truth_contracts.py",
    "kernel/__init__.py",
    "kernel/contracts/__init__.py",
    "kernel/contracts/work.py",
    "kernel/contracts/capability.py",
    "kernel/standalone_agent/ba/__init__.py",
    "kernel/standalone_agent/ba/claude.py",
    "kernel/standalone_agent/ba/claude_host.py",
    "kernel/standalone_agent/ba/claude_model.py",
    "kernel/standalone_agent/ba/claude_usage.py",
    "kernel/standalone_agent/ba/clauses.py",
    "kernel/standalone_agent/ba/records.py",
    "kernel/standalone_agent/ba/scripted.py",
    "kernel/standalone_agent/graph/__init__.py",
    "kernel/standalone_agent/graph/factory.py",
    "kernel/standalone_agent/graph/hooks.py",
    "kernel/standalone_agent/__init__.py",
    "kernel/standalone_agent/runner.py",
    "kernel/standalone_agent/cli.py",
    "kernel/standalone_agent/graph_node.py",
    "kernel/standalone_agent/ba_lint/__init__.py",
    "kernel/standalone_agent/ba_lint/ac_lint.py",
    "kernel/standalone_agent/ba_lint/ac_snapshot.py",
    "kernel/standalone_agent/ba_lint/ba_lint_loop.py",
    "kernel/standalone_agent/output.py",
    # The run list and status (DK-900e-2): the command and what the run store loads.
    "kernel/graphs/__init__.py",
    # answer, submit and cancel, and the interaction core they record through (DK-900f-1).
    "kernel/graphs/answering/__init__.py",
    "kernel/graphs/answering/commands.py",
    "kernel/graphs/answering/continuation.py",
    "kernel/graphs/answering/dialogue.py",
    "kernel/graphs/answering/operations.py",
    "kernel/graphs/answering/relaying.py",
    "kernel/graphs/answering/waiting.py",
    "kernel/interaction/__init__.py",
    "kernel/interaction/channel_proof.py",
    "kernel/interaction/core.py",
    "kernel/interaction/os_user.py",
    "kernel/graphs/cli.py",
    # wait and result, which the command surface imports (DK-900e-3, DK-900e-5).
    *(f"kernel/graphs/following/{name}.py" for name in ("__init__", "look", "result", "wait")),
    # index-status (DK-900e-2-iii).
    "kernel/graphs/run_index/__init__.py",
    "kernel/graphs/run_index/probe.py",
    "kernel/graphs/record_fields.py",
    # resume, and the run's locks that status and wait read (DK-900f-2).
    *(f"kernel/graphs/resuming/{name}.py" for name in (
        "__init__", "command", "continuation", "failure", "fingerprint", "handover", "launch",
        "liveness", "workspace")),
    # Starting a run in its own process (DK-900e-1).
    "kernel/graphs/routes.py",
    "kernel/graphs/worker.py",
    # The watching of a pull request, which the worker and the run list import (DK-900e-1-iii).
    *(f"kernel/graphs/pr_watch/{name}.py" for name in (
        "__init__", "block", "gh_call", "pull_request", "reported", "settings", "wake", "watcher")),
    # Model steps of a route graph and their shipped defaults (DK-900b-2).
    "kernel/graphs/model_step.py",
    "kernel/graphs/model_step_repeat.py",
    "kernel/graphs/model_step_settings.py",
    "kernel/graphs/model_steps.json",
    "kernel/graphs/run_facts.py",
    "kernel/graphs/run_history.py",
    # What the run list shows of a run, and how the runner records it (BO-4600f-1, f-2, f-5).
    *(f"kernel/graphs/run_list/{name}.py" for name in (
        "__init__", "criteria", "priority", "relayed", "sign_off", "step_records", "steps", "tracking",
        "view")),
    "kernel/graphs/run_control.py",
    "kernel/graphs/run_states.json",
    "kernel/graphs/run_workspaces.py",
    "kernel/graphs/runtime.py",
    "kernel/persistence/__init__.py",
    "kernel/persistence/base.py",
    "kernel/persistence/fsutil.py",
    "kernel/persistence/recorded_cancel.py",
    "kernel/persistence/run_store.py",
    "kernel/persistence/relay.py",
    "kernel/persistence/run_view_fields.py",
    "kernel/persistence/step_run.py",
    "kernel/observability/run_usage.py",
    "kernel/observability/call_record.py",
    "kernel/observability/__init__.py",
    "kernel/observability/correlation.py",
    "kernel/observability/tracer.py",
}
_SCHEMAS = ("cli-assignment", "cli-result", "ba-input", "ba-output",
            "build-assignment", "build-input", "testwriter-output", "coder-output",
            "planning-assignment", "planning-input", "planning-output", "planning-handoff",
            "review-assignment", "review-input", "review-verdict", "wrong-version-reply")
_TRUTH = "docs/product-truth"
#: Repository schemas the planning checks validate against, shipped beside the validators.
_TRUTH_SCHEMAS = ("ac-triage-output", "pt-classifier-output", "design-prepass-report", "flow",
                  "mock-data", "mockup")


def _runtime_files(root: Path) -> dict[str, str]:
    """Map source names to install-relative names, including the optional graph entry point."""
    required = _REQUIRED.copy()
    for package in ("contracts", "standalone_agent"):
        required.update(
            path.relative_to(root).as_posix()
            for path in (root / "kernel" / package).glob("*.py")
        )
    required.update(
        path.relative_to(root).as_posix() for path in (root / _TRUTH / "scripts").glob("*.py"))
    # The product-truth scripts keep their place below docs/: they derive their package root
    # from it, which must be the install and never the workspace.
    files = {path: path for path in sorted(required)}
    for schema in _TRUTH_SCHEMAS:
        files[f"{_TRUTH}/schemas/{schema}.schema.json"] = f"{_TRUTH}/schemas/{schema}.schema.json"
    for schema in _SCHEMAS:
        name = f"standalone-{schema}.schema.json"
        files[f"{_TRUTH}/schemas/{name}"] = f"schemas/{name}"
    files["config/ac_store_schema.json"] = "schemas/ac_store_schema.json"
    files["config/kernel_config.default.json"] = "config/kernel_config.default.json"
    files["templates/bin/requirements-standalone-agent.txt"] = "requirements-standalone-agent.txt"
    files["templates/bin/requirements-standalone-graph.txt"] = "requirements-standalone-graph.txt"
    files["templates/bin/leafcutter"] = "bin/leafcutter"
    files["templates/bin/leafcutter.cmd"] = "bin/leafcutter.cmd"
    return files


def build_standalone_agent_runtime(
    target_root: Path, config: dict[str, Any], dry_run: bool, force: bool,
) -> int:
    """Deploy the standalone runtime using the normal overwrite and failure rules."""
    import build_phases as bp

    return deploy_files("build_standalone_agent_runtime", _runtime_files(bp.PACKAGE_ROOT),
                        target_root, dry_run, force)


def deploy_files(
    phase: str, files: dict[str, str], target_root: Path, dry_run: bool, force: bool,
) -> int:
    """Copy package files (source name to install name) for one phase.

    Args:
        phase: Phase named in a deploy failure.
        files: Source name below the package root to name below the output root.
        target_root: The consolidated output root.
        dry_run: Report without writing.
        force: Overwrite existing files.

    Returns:
        Number of files written or, in a dry run, that would be written.
    """
    import build_phases as bp

    written = 0
    for source, target in files.items():
        src = bp.PACKAGE_ROOT / source
        dest = target_root / target
        if not src.is_file():
            bp.record_deploy_failure(phase, target, src)
            continue
        if not bp._should_overwrite(dest, force):
            continue
        unchanged = bp._files_content_identical(src, dest)
        if not dry_run:
            if not unchanged:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            if target == "bin/leafcutter":
                dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        if unchanged:
            bp._uptodate_count += 1
        else:
            print(f"  {target}")
            written += 1
    return written


# DECISION HISTORY
# 2026-12-26 [DK-900c-1] Ship the step record and the usage records the run store and runtime
# load. (#DK-900c-1)
# 2026-12-25 [DK-900e-3] Ship wait and result with the command that imports them. (#DK-900e-3)
# 2026-12-25 [DK-900f-1] Ship the answering commands. (#DK-900f-1)
# 2026-12-25 [DK-900e-1] Ship the route registry and the run's worker. (#DK-900e-1)
# 2026-12-25 [DK-900g-1] The copy rule moved into deploy_files, shared with the graph-run
# phase. What this phase installs is unchanged. (#DK-900g-1)
# 2026-12-25 [DK-700a-5] Ship pr-reviewer and test-breaker and their schemas. (#DK-700a-5)
# 2026-12-24 [DK-700a-5-x] Ship the planning roles, their schemas and the product-truth
# validators they run. (#DK-700a-5-x)
# 2026-12-24 [DK-700a-5-x] Ship the modules the model contracts import and the deny rules;
# install the validators below docs/ so their package root is the install. (#DK-700a-5-x)
# 2026-12-24 [DK-900e-2-iv] Ship the decision run readers of the run list. (#DK-900e-2-iv)
# 2026-12-24 [DK-900e-2] Ship the run command (kernel/graphs) and the run store with it. (#DK-900e-2)
# 2026-12-26 [DK-900e-1-iii] Ship the watching of a pull request with the run command. (#DK-900e-1-iii)
# 2026-12-21 [DK-700a-2-ii] Require both BA authors and their shared rendering code
# in each install. A missing provider module must be reported at build time.
# 2026-12-20 [DK-700e-1] Ship only the contracts and standalone packages.
# Both move with the launcher and need no scheduler, retrieval service or checkout.
# ================================================================================
# - 2026-12-21 10:00 [python-coder]: Deployed the thin graph_node.py alongside the base
#   runtime, plus the separate opt-in requirements-standalone-graph.txt. The base
#   requirements-standalone-agent.txt still declares no LangGraph dependency, so the
#   installed direct-run CLI keeps zero dependency on a running scheduler or graph
#   service (DK-700f-1-i) while DK-700f-1's thin graph node ships for callers who opt in.
#   (#DK-700f-1/graph-node-parity)
# - 2026-12-22 12:00 [python-coder]: Required the lint loop, snapshot, lint and output
#   modules so a missing one fails the build. (#DK-700f-5)
# - 2026-12-24 12:04 [python-coder]: Ship the build roles' schemas and require the role-family and
#   rights modules. (#DK-700a-5-xi)
# - 2026-12-24 23:00 [python-coder]: Ship the model-step modules and their defaults.
#   (#DK-900b-2)
# - 2026-12-30 [python-coder]: Ship the repeat of a refused step. (#DK-900b-2-vii)
# - 2026-12-30 10:00 [python-coder]: Ship the sign-off and step-record readers that the run
#   command imports. (#BO-4600f-5)
# - 2026-12-30 [python-coder]: Ship the passing on of an answer. (#DK-900f-1-v)
# - 2026-12-30 [python-coder]: Ship the rules of a page requirement. (#BO-3500e-3)
# - 2026-12-30 [python-coder]: Ship enrich_answer, the it-po's answer form. (#DK-900d-2-vi)
# - 2026-12-31 [python-coder]: Ship build_demands, what no author may write. (#DK-900d-1-vi)
# - 2026-12-31 [python-coder]: Ship declared_files, which requirement names its files.
#   (#DK-900d-1-viii)
# - 2027-01-01 [python-coder]: Ship finding, which file a review finding points at.
#   (#DK-900b-1-xviii)
# - 2027-01-02 [python-coder]: Ship checklist, the lines a review answers. (#DK-900b-1-xix)
