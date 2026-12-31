"""
MODULE: kernel.graphs.planning.checks.step
GOAL: The check step of a stage: put the drafts into a copy of the workspace, let the store's
    own scripts generate and check there, and keep the resulting bytes.
BUSINESS CONTEXT: DK-900d-1. The person approves the bytes that will be saved, repaired parents
    and generated files included; until then no store changes, and a check never touches what a
    person is working on.
ARCHITECTURE: What the gate is compared against later is the content of HEAD, so an edit a
    person made meanwhile is noticed instead of overwritten. An author that creates records may
    not name a stored one.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.planning import routing, workspace
from kernel.graphs.planning.checks import index, scripts, trial_copy
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv

#: The authors whose every record is new.
_CREATORS = ("po", "ba")
_FEATURE = re.compile(r"\d[a-z]+$")  # an L1 id


def _check_new(state: PlanningState, stage: str, root: Path, node: str) -> None:
    """A creating author proposes no stored id, and the analyst gets at most one new L1."""
    ids = [name.removesuffix(".yaml") for name in state["proposals"]]
    stored = sorted(item for item in ids if workspace.find_record(root, item) is not None)
    if stored:
        raise StageStop(node, kind="check_failed", code="proposes_stored_id", remedy=(
            f"the author proposed new records under stored ids: {', '.join(stored)}; "
            "nothing was written"))
    features = sorted(item for item in ids if _FEATURE.search(item))
    if stage == "po" and state["route"] == "strategic" and "ba" in state["stages"] \
            and len(features) > 1:
        raise StageStop(node, kind="check_failed", code="analyst_takes_one_parent", remedy=(
            "the business analyst takes exactly one L1 per run; the product owner proposed: "
            f"{', '.join(features)}. Plan one feature per run."))


def _trial(env: RunEnv, stage: str, root: Path, targets: Mapping[str, str],
           ids: list[str]) -> tuple[dict[str, str | None], dict[str, str | None]]:
    """Generate and check the drafts in a copy; return the changed files and what HEAD holds."""
    node = f"check_{stage}"
    with trial_copy.trial_copy(root, env.run_dir / trial_copy.FOLDER) as copy:
        for path, text in targets.items():
            workspace.write_text(copy / path, text)
        spec = routing.STAGES[stage]
        if spec.truth_need:
            index.register(copy, targets)
        scripts.run_truth_script(copy, node, scripts.GENERATOR, "product_truth_generate_failed")
        if spec.truth_need:
            scripts.run_truth_script(copy, node, scripts.VALIDATOR, "product_truth_invalid")
        if spec.rule_stage:
            scripts.check_rules(env, copy, spec.rule_stage, node)
            scripts.check_limits(env, copy, ids, node)
        changes = workspace.store_changes(copy)
        files = {path: workspace.read_text(copy / path) for path in sorted(changes)}
        workspace.restore(copy, changes)
        return files, {path: workspace.read_text(copy / path) for path in files}


def _stored(state: PlanningState, root: Path, ids: list[str]) -> dict[str, str | None]:
    """The stored content of the run's records, which approving will write to."""
    found = {}
    for ac_id in ids:
        path = workspace.find_record(root, ac_id)
        if path is not None:
            found[path.relative_to(root).as_posix()] = workspace.read_text(path)
    return found


def _show(draft_dir: Path, files: Mapping[str, str | None]) -> None:
    """Put the bytes the gate is about into the draft folder, for reading."""
    truth = f"{workspace.TRUTH_ROOT}/"
    for path, text in files.items():
        name = path[len(truth):] if path.startswith(truth) else Path(path).name
        workspace.write_text(draft_dir / name, text)


def _other_ids(state: PlanningState, stage: str) -> list[str]:
    """The run's ids without those only an earlier draft of this stage named."""
    drafted = state["stage_ids"]
    elsewhere = {item for name, ids in drafted.items() if name != stage for item in ids}
    dropped = set(drafted.get(stage, [])) - elsewhere
    return [item for item in state["ac_ids"] if item not in dropped]


def check(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Code step: check the author's output and fix what the gate shows and the save writes."""
    root = Path(state["workspace"])
    proposals = state["proposals"]
    update: dict[str, Any] = {}
    if routing.STAGES[stage].truth_need:
        targets = {f"{workspace.TRUTH_ROOT}/{name}": text for name, text in proposals.items()}
        ids: list[str] = []
    else:
        if stage in _CREATORS:
            _check_new(state, stage, root, f"check_{stage}")
        targets = workspace.place_records(root, state["component"], proposals)
        ids = [name.removesuffix(".yaml") for name in proposals]
        update["stage_ids"] = {**state["stage_ids"], stage: ids}
        update["ac_ids"] = list(dict.fromkeys([*_other_ids(state, stage), *ids]))
    files: dict[str, str | None]
    if state.get("unsettled"):  # cannot be approved: shown as drafted, nothing is generated
        files, before = {**targets}, {path: workspace.read_text(root / path) for path in targets}
    else:
        files, before = _trial(env, stage, root, targets, ids)
    if stage == routing.FINAL_STAGE:
        # Approving writes to every record of the run, so the gate names each of them.
        for path, text in _stored(state, root, update.get("ac_ids", state["ac_ids"])).items():
            files.setdefault(path, text)
            before.setdefault(path, text)
    _show(Path(state["draft_dir"]), files)
    again = state.get("redraft") or {}
    runtime.record_step(env.store, env.run_id, f"check_{stage}", "code",
                        attempt=again["attempt"] if again.get("stage") == stage else 1)
    base = {path: workspace.fingerprint(before[path]) for path in files}
    return {**update, "files": files, "base": base}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: A draft only a person can complete is not tried out. (#DK-900d-1-viii)
# - 2026-12-27 [python-coder]: A new draft replaces the stage's earlier ids. (#DK-900d-3)
# - 2026-12-25 [python-coder]: The check runs in a copy and refuses a stored id. (#DK-900d-1)
# ====================================================================
