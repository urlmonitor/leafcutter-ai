"""
MODULE: build_phases_graph_runs
GOAL: Install what the LangGraph runs need into the consumer's private output root, and refuse
    a build that would leave something out or ship an untested run engine.
BUSINESS CONTEXT: DK-900g-1: every project that installs Leafcutter gets the run packages, the
    saved-state store access, the shared interaction core and the pinned run requirements. A
    missing module or data file, or a drifted pin, must fail here and not at the adopter.
ARCHITECTURE: GRAPH_RUN_FILES is the whole carried set below kernel/, closed on itself; to
    carry another file, add one line. The phase runs directly after the standalone agent
    phase and copies through its deploy_files, so both follow the same overwrite rules.
    check_graph_run_closure runs with the other preflight guards, before anything is written.
    A package __init__ that loads names lazily (PEP 562) does not need every module behind
    them; a carried file that imports such a name needs the module defining it.
"""

# criterion: DK-900b-1-xvi
# criterion: DK-900b-1-xviii
# criterion: DK-1300a-1
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Any

from build_phases_standalone_agent import build_standalone_agent_runtime, deploy_files
from build_referential_integrity_closure import ClosureAnalysisError, direct_dependencies

__all__ = ["GRAPH_RUN_FILES", "build_graph_runs_runtime", "build_standalone_agent_runtime",
           "check_graph_run_closure"]

GRAPH_RUN_FILES: tuple[str, ...] = (
    "kernel/__init__.py",
    "kernel/contracts/__init__.py",
    "kernel/contracts/base.py",
    "kernel/contracts/capability.py",
    "kernel/contracts/context.py",
    "kernel/contracts/decision.py",
    "kernel/contracts/entity_context.py",
    "kernel/contracts/enums.py",
    "kernel/contracts/evidence.py",
    "kernel/contracts/interaction.py",
    "kernel/contracts/payloads.py",
    "kernel/contracts/payloads_human.py",
    "kernel/contracts/query.py",
    "kernel/contracts/retrieval_needs.py",
    "kernel/contracts/run.py",
    "kernel/contracts/schema_catalog.py",
    "kernel/contracts/split.py",
    "kernel/contracts/task.py",
    "kernel/contracts/verbatim.py",
    "kernel/contracts/work.py",
    "kernel/graphs/__init__.py",
    "kernel/graphs/answering/__init__.py",
    "kernel/graphs/answering/commands.py",
    "kernel/graphs/answering/continuation.py",
    "kernel/graphs/answering/dialogue.py",
    "kernel/graphs/answering/operations.py",
    "kernel/graphs/answering/relaying.py",
    "kernel/graphs/answering/waiting.py",
    "kernel/graphs/build_run/__init__.py",
    "kernel/graphs/build_run/answer.py",
    "kernel/graphs/build_run/api.py",
    "kernel/graphs/build_run/author_steps.py",
    "kernel/graphs/build_run/delivery_steps.py",
    "kernel/graphs/build_run/done_mark/__init__.py",
    "kernel/graphs/build_run/done_mark/rehearsal.py",
    "kernel/graphs/build_run/drive.py",
    "kernel/graphs/build_run/existing_test_runs/__init__.py",
    *(f"kernel/graphs/build_run/file_choice/{name}.py" for name in (
        "__init__", "git_read", "record", "search", "snapshot")),
    "kernel/graphs/build_run/finish_steps.py",
    "kernel/graphs/build_run/gate_steps.py",
    "kernel/graphs/build_run/graph.py",
    "kernel/graphs/build_run/merge_question/__init__.py",
    "kernel/graphs/build_run/merge_question/merge.py",
    "kernel/graphs/build_run/merge_question/question.py",
    "kernel/graphs/build_run/pages/__init__.py",
    "kernel/graphs/build_run/pages/admission.py",
    "kernel/graphs/build_run/pages/gate.py",
    "kernel/graphs/build_run/preflight.py",
    "kernel/graphs/build_run/re_preparation/__init__.py",
    "kernel/graphs/build_run/request.py",
    *(f"kernel/graphs/build_run/review_return/{name}.py" for name in (
        "__init__", "findings", "turn")),
    "kernel/graphs/build_run/scripts.py",
    "kernel/graphs/build_run/state.py",
    "kernel/graphs/build_run/type_check.py",
    "kernel/graphs/cli.py",
    "kernel/graphs/following/__init__.py",
    "kernel/graphs/following/look.py",
    "kernel/graphs/following/result.py",
    "kernel/graphs/following/wait.py",
    "kernel/graphs/model_step.py",
    "kernel/graphs/model_step_repeat.py",
    "kernel/graphs/model_step_settings.py",
    "kernel/graphs/model_steps.json",
    "kernel/graphs/plan_feature.py",
    "kernel/graphs/planning/__init__.py",
    "kernel/graphs/planning/answer.py",
    "kernel/graphs/planning/assignments.py",
    "kernel/graphs/planning/author_steps.py",
    *(f"kernel/graphs/planning/checks/{name}.py" for name in (
        "__init__", "derived", "index", "scripts", "step", "tree_limits", "trial_copy")),
    "kernel/graphs/planning/drive.py",
    "kernel/graphs/planning/evidence/__init__.py",
    "kernel/graphs/planning/evidence/file_proposals.py",
    "kernel/graphs/planning/gate_steps.py",
    "kernel/graphs/planning/graph.py",
    "kernel/graphs/planning/models.py",
    "kernel/graphs/planning/preflight.py",
    "kernel/graphs/planning/request.py",
    "kernel/graphs/planning/routing.py",
    "kernel/graphs/planning/save_steps.py",
    "kernel/graphs/planning/start_steps.py",
    "kernel/graphs/planning/state.py",
    "kernel/graphs/planning/workspace.py",
    "kernel/graphs/pr_watch/__init__.py",
    "kernel/graphs/pr_watch/block.py",
    "kernel/graphs/pr_watch/gh_call.py",
    "kernel/graphs/pr_watch/pull_request.py",
    "kernel/graphs/pr_watch/reported.py",
    "kernel/graphs/pr_watch/settings.py",
    "kernel/graphs/pr_watch/wake.py",
    "kernel/graphs/pr_watch/watcher.py",
    "kernel/graphs/record_fields.py",
    *(f"kernel/graphs/resuming/{name}.py" for name in (
        "__init__", "command", "continuation", "failure", "fingerprint", "handover", "launch",
        "liveness", "workspace")),
    "kernel/graphs/routes.py",
    "kernel/graphs/run_control.py",
    "kernel/graphs/run_facts.py",
    "kernel/graphs/run_history.py",
    "kernel/graphs/run_index/__init__.py",
    "kernel/graphs/run_index/probe.py",
    "kernel/graphs/run_list/__init__.py",
    "kernel/graphs/run_list/criteria.py",
    "kernel/graphs/run_list/priority.py",
    "kernel/graphs/run_list/relayed.py",
    "kernel/graphs/run_list/sign_off.py",
    "kernel/graphs/run_list/step_records.py",
    "kernel/graphs/run_list/steps.py",
    "kernel/graphs/run_list/tracking.py",
    "kernel/graphs/run_list/view.py",
    "kernel/graphs/run_states.json",
    "kernel/graphs/run_workspaces.py",
    "kernel/graphs/runtime.py",
    *(f"kernel/graphs/test_block/{name}.py" for name in (
        "__init__", "graph", "state", "steps")),
    "kernel/graphs/worker.py",
    *(f"kernel/graphs/workspace_steps/{name}.py" for name in (
        "__init__", "drafts", "env", "gates", "models", "scripts", "tree")),
    "kernel/interaction/__init__.py",
    "kernel/interaction/channel_proof.py",
    "kernel/interaction/core.py",
    "kernel/interaction/os_user.py",
    "kernel/observability/__init__.py",
    "kernel/observability/correlation.py",
    "kernel/observability/run_usage.py",
    "kernel/observability/call_record.py",
    "kernel/observability/tracer.py",
    "kernel/persistence/__init__.py",
    "kernel/persistence/base.py",
    "kernel/persistence/checkpointer.py",
    "kernel/persistence/fsutil.py",
    "kernel/persistence/recorded_cancel.py",
    "kernel/persistence/run_store.py",
    "kernel/persistence/relay.py",
    "kernel/persistence/run_view_fields.py",
    "kernel/persistence/step_run.py",
    "kernel/standalone_agent/__init__.py",
    "kernel/standalone_agent/ba/__init__.py",
    "kernel/standalone_agent/ba/claude.py",
    "kernel/standalone_agent/ba/claude_host.py",
    "kernel/standalone_agent/ba/claude_model.py",
    "kernel/standalone_agent/ba/claude_usage.py",
    "kernel/standalone_agent/ba/clauses.py",
    "kernel/standalone_agent/ba/records.py",
    "kernel/standalone_agent/ba/scripted.py",
    "kernel/standalone_agent/effective_rights.py",
    "kernel/standalone_agent/errors.py",
    "kernel/standalone_agent/families/__init__.py",
    "kernel/standalone_agent/families/admitted.py",
    *(f"kernel/standalone_agent/families/{name}.py" for name in (
        "build_case", "build_demands", "build_paths")),
    "kernel/standalone_agent/families/planning/__init__.py",
    "kernel/standalone_agent/families/planning/case.py",
    "kernel/standalone_agent/families/profiles.py",
    "kernel/standalone_agent/families/review/__init__.py",
    "kernel/standalone_agent/families/review/checklist.py",
    "kernel/standalone_agent/families/review/finding.py",
    "kernel/standalone_agent/flow_resolution.py",
    "kernel/standalone_agent/graph_node.py",
    "kernel/standalone_agent/invocation.py",
    "kernel/standalone_agent/parent_lookup.py",
    "kernel/standalone_agent/paths.py",
    "kernel/standalone_agent/providers.py",
    "kernel/standalone_agent/read_budget.py",
    "kernel/standalone_agent/runner.py",
    "kernel/standalone_agent/schemas.py",
)
_PHASE = "build_graph_runs_runtime"
_REQUIREMENTS = "templates/bin/requirements-standalone-graph.txt"
_REQUIREMENTS_TARGET = "requirements-standalone-graph.txt"
_DEVELOPER = "requirements-dev.txt"
_GRAPH_PINS = ("langgraph", "langgraph-checkpoint-sqlite")
_PIN_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s#;]+)", re.MULTILINE)


def build_graph_runs_runtime(
    target_root: Path, config: dict[str, Any], dry_run: bool, force: bool,
) -> int:
    """Deploy the graph-run files and their requirements file.

    Args:
        target_root: The consolidated output root.
        config: Merged build config (the phase signature; nothing is read from it).
        dry_run: Report without writing.
        force: Overwrite existing files.

    Returns:
        Number of files written or, in a dry run, that would be written.
    """
    files = {name: name for name in GRAPH_RUN_FILES}
    files[_REQUIREMENTS] = _REQUIREMENTS_TARGET
    return deploy_files(_PHASE, files, target_root, dry_run, force)


def _module_files(root: Path, dotted: str) -> list[str]:
    """Return the package files a dotted module name stands for, if it is one of ours."""
    stem = dotted.replace(".", "/")
    return [name for name in (f"{stem}.py", f"{stem}/__init__.py") if (root / name).is_file()]


def _imported_files(root: Path, node: ast.stmt) -> set[str]:
    """Return the package files one absolute import statement loads."""
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
        names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
    else:
        return set()
    return {found for name in names for found in _module_files(root, name)}


def _is_lazy_package(tree: ast.Module) -> bool:
    """Tell whether a package __init__ loads its exported names on first use."""
    return any(isinstance(node, ast.FunctionDef) and node.name == "__getattr__"
               for node in tree.body)


def _parsed(path: Path) -> ast.Module:
    """Parse one package file.

    Raises:
        ClosureAnalysisError: The file cannot be read or parsed.
    """
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as exc:
        raise ClosureAnalysisError(path, str(exc)) from exc


def _lazy_exports(root: Path, package: str) -> dict[str, str]:
    """Map each name a lazy package exports to the module its TYPE_CHECKING block names."""
    init = root / package.replace(".", "/") / "__init__.py"
    if not init.is_file():
        return {}
    tree = _parsed(init)
    if not _is_lazy_package(tree):
        return {}
    return {
        alias.asname or alias.name: node.module
        for block in tree.body if isinstance(block, ast.If)
        for node in block.body if isinstance(node, ast.ImportFrom) and node.module
        for alias in node.names
    }


def _lazy_name_files(root: Path, tree: ast.Module) -> set[str]:
    """Return the modules behind the lazily exported names a file imports."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ImportFrom) and node.module and not node.level):
            continue
        exports = _lazy_exports(root, node.module)
        for alias in node.names:
            found.update(_module_files(root, exports.get(alias.name, "")))
    return found


def _needed_by(root: Path, name: str) -> set[str]:
    """Return every package file that must be installed beside *name*.

    Raises:
        ClosureAnalysisError: The file, or a package it imports from, cannot be analysed.
    """
    parts = name.split("/")[:-1]
    needed = {f"{'/'.join(parts[:depth])}/__init__.py" for depth in range(1, len(parts) + 1)}
    needed = {init for init in needed if (root / init).is_file()}
    if not name.endswith(".py"):
        return needed
    resolved = direct_dependencies(root / name, root)
    tree = _parsed(root / name)
    if name.endswith("/__init__.py") and _is_lazy_package(tree):
        resolved = {dep for dep in resolved if not dep.endswith(".py")}
        for node in tree.body:
            resolved |= _imported_files(root, node)
    return needed | resolved | _lazy_name_files(root, tree)


def _file_findings(root: Path) -> list[str]:
    """Return one line per file the carried set reads but does not hold, or cannot find."""
    carried = set(GRAPH_RUN_FILES)
    lines: list[str] = []
    readers: dict[str, str] = {}
    for name in GRAPH_RUN_FILES:
        if not (root / name).is_file():
            lines.append(
                f"[CLOSURE GUARD] MISSING RUN FILE: '{name}' is carried by the '{_PHASE}' "
                "phase but is not in the package source.")
            continue
        try:
            needed = _needed_by(root, name)
        except ClosureAnalysisError as exc:
            lines.append(f"[CLOSURE GUARD] UNANALYSABLE SCRIPT: run file '{name}': {exc.reason}")
            continue
        for dependency in sorted(needed - carried):
            readers.setdefault(dependency, name)
    lines.extend(
        f"[CLOSURE GUARD] UNDEPLOYED DEPENDENCY: deployed script '{reader}' resolves "
        f"'{missing}', but no deploy phase carries it for the graph runs. Add it to "
        f"GRAPH_RUN_FILES of the '{_PHASE}' phase (scripts/build_phases_graph_runs.py)."
        for missing, reader in sorted(readers.items()))
    return lines


def _normalised(name: str) -> str:
    """Fold a package name the PEP 503 way."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _read_pins(path: Path) -> dict[str, str]:
    """Return the exact '==' pins of a requirements file by normalised name.

    Raises:
        OSError: The file cannot be read.
        UnicodeError: The file is not UTF-8.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"[PIN GUARD] cannot read {path}: {exc}", file=sys.stderr)
        raise
    return {_normalised(name): version for name, version in _PIN_RE.findall(text)}


def _pin_findings(root: Path) -> list[str]:
    """Return one line per graph pin that is missing or differs from the developer pin."""
    try:
        shipped, developed = _read_pins(root / _REQUIREMENTS), _read_pins(root / _DEVELOPER)
    except (OSError, UnicodeError) as exc:
        return [f"[PIN GUARD] the graph pins cannot be checked: {exc}"]
    lines: list[str] = []
    for name in _GRAPH_PINS:
        if name not in developed:
            lines.append(f"[PIN GUARD] '{name}' has no '==' pin in {_DEVELOPER}.")
        elif name not in shipped:
            lines.append(f"[PIN GUARD] '{name}' is not pinned in {_REQUIREMENTS}; "
                         f"{_DEVELOPER} pins {developed[name]}.")
        elif shipped[name] != developed[name]:
            lines.append(f"[PIN GUARD] '{name}': {_REQUIREMENTS} ships {shipped[name]}, "
                         f"{_DEVELOPER} pins {developed[name]}.")
    return lines


def check_graph_run_closure(package_root: Path) -> int:
    """Preflight: refuse a build whose graph-run install would be incomplete or untested.

    A package tree without a kernel/ folder carries no runs and is left to the other guards.

    Args:
        package_root: Absolute path to the leafcutter package root.

    Returns:
        0 when the carried set is complete and the graph pins match; otherwise 1, with one
        line per finding on stderr.
    """
    if not (package_root / "kernel").is_dir():
        return 0
    lines = _file_findings(package_root) + _pin_findings(package_root)
    for line in lines:
        print(line, file=sys.stderr)
    return 1 if lines else 0


# DECISION HISTORY
# 2027-01-02 [DK-1300a-1] Carry the test block and what it shares with the build run.
# (#DK-1300a-1)
# 2027-01-01 [DK-900b-1-xviii] Carry the return of serious review findings. (#DK-900b-1-xviii)
# 2027-01-01 [DK-900b-1-xvi] Carry the re-preparation of a wrong version. (#DK-900b-1-xvi)
# 2026-12-31 [DK-900b-1-xii] Carry the existing-tests run and the file search. (#DK-900b-1-xii)
# 2026-12-31 [DK-900d-1-vii] Carry the file search and the file proposals. (#DK-900d-1-vii)
# 2026-12-30 [DK-900f-1-v] Carry the passing on of an answer. (#DK-900f-1-v)
# 2026-12-25 [DK-900g-1] Carry the graph runs in their own phase and guard the carried set and
# the two graph pins before anything is written. The list is explicit so that a new module is a
# visible one-line change. (#DK-900g-1)
# 2026-12-25 [DK-900d-1] Carry the planning route. (#DK-900d-1)
# 2026-12-25 [DK-900e-3] Carry the wait and result package. (#DK-900e-3) (#DK-900e-5)
# 2026-12-26 [DK-900b-1-i] Carry the reading of the pull request. (#DK-900b-1-i)
# 2026-12-26 [DK-900c-1] Carry the step record and the usage records. (#DK-900c-1)
# 2026-12-26 [DK-900e-1-iii] Carry the watching of a pull request. (#DK-900e-1-iii)
# 2026-12-30 [DK-900b-2-vii] Carry the repeat of a refused step. (#DK-900b-2-vii)
# 2026-12-30 [BO-3500e-2, -3] Carry the schema reader and the page gate. (#BO-3500e-2) (#BO-3500e-3)
# 2027-01-02 [DK-900b-1-xix, -xx] Carry the checklist and the type check. (#DK-900b-1-xix) (#DK-900b-1-xx)
