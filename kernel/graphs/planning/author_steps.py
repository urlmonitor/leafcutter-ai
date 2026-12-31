"""
MODULE: kernel.graphs.planning.author_steps
GOAL: The authoring steps of a stage: the design pre-pass of the test design and the author's
    model step.
BUSINESS CONTEXT: DK-900d-1. An author proposes files into the run's draft folder; nothing
    reaches a store before the gate.
ARCHITECTURE: Each function takes (env, state, stage) and returns a state update. The pre-pass
    is the same script the test designer's admission runs again, with the same arguments.
"""

from __future__ import annotations

from collections.abc import Iterator
import json
import logging
from pathlib import Path
from typing import Any, cast

import yaml

from kernel.graphs import runtime
from kernel.graphs.planning import assignments, models, preflight, routing, workspace
from kernel.graphs.planning.evidence import file_proposals
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv

#: What every author's starting context is built from.
_AUTHOR_KEYS = ("request", "classification", "saved_artifacts")
_PRE_PASS = "scripts/ac_store/design_prepass.py"

logger = logging.getLogger(__name__)


def _dump(value: Any) -> str:
    """One line of JSON; the characters that end a line without being one are escaped."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text.replace("\x85", "\\u0085").replace("\u2028", "\\u2028").replace(
        "\u2029", "\\u2029")


class _KeyTwice(ValueError):
    """A key occurs twice in a stored object, so a change named by it could mean either."""

    def __init__(self) -> None:
        super().__init__("a key occurs twice in the stored file")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object of a stored file, refused when a key occurs twice in it."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise _KeyTwice
    return found


def _by_id(entries: list[Any]) -> dict[str, Any] | None:
    """The entries under their ids; None unless every entry has a plain id of its own."""
    found: dict[str, Any] = {}
    for entry in entries:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str | int) or _dump(ident) in found:
            return None
        found[_dump(ident)] = entry
    return found


def _changes(path: list[Any], old: Any, new: Any) -> Iterator[dict[str, Any]]:
    """What turns ``old`` into ``new``, each change named by its own path."""
    if json.dumps(old, sort_keys=True) == json.dumps(new, sort_keys=True):
        return
    if isinstance(old, dict) and isinstance(new, dict):
        yield from _object_changes(path, old, new)
    elif isinstance(old, list) and isinstance(new, list):
        yield from _list_changes(path, old, new)
    else:
        yield {"change": path, "old": old, "new": new}


def _object_changes(
    path: list[Any], old: dict[str, Any], new: dict[str, Any],
) -> Iterator[dict[str, Any]]:
    """The changes of an object's keys."""
    for name, value in old.items():
        if name in new:
            yield from _changes([*path, name], value, new[name])
        else:
            yield {"remove": [*path, name], "old": value}
    for name, value in new.items():
        if name not in old:
            yield {"add key": [*path, name], "value": value}


def _list_changes(path: list[Any], old: list[Any], new: list[Any]) -> Iterator[dict[str, Any]]:
    """The changes of a list: by the entries' ids; without ids by position, and the whole list
    when its length changed, since positions then say nothing."""
    before, after = _by_id(old), _by_id(new)
    if before is None or after is None:
        if len(old) != len(new):
            yield {"change": path, "old": old, "new": new}
            return
        for position, (one, other) in enumerate(zip(old, new, strict=True)):
            yield from _changes([*path, position], one, other)
        return
    for ident, entry in before.items():
        if ident in after:
            yield from _changes([*path, {"id": entry["id"]}], entry, after[ident])
        else:
            yield {"remove": [*path, {"id": entry["id"]}], "old": entry}
    yield from ({"append to": path, "value": entry}
                for ident, entry in after.items() if ident not in before)
    reached = [*(i for i in before if i in after), *(i for i in after if i not in before)]
    if reached != list(after):
        yield {"order of": path, "ids": [entry["id"] for entry in after.values()]}


def _json_changes(name: str, stored: str, drafted: str) -> str:
    """A JSON file as one compact line, or as its changes against the stored one if shorter."""
    try:
        after = json.loads(drafted)
    except ValueError as exc:
        logger.warning("draft %s is shown as it is, not being JSON: %s", name, exc)
        return f"### {name}\n{drafted}"
    compact = _dump(after)
    try:
        before = json.loads(stored, object_pairs_hook=_unique)
        changes = "\n".join(_dump(change) for change in _changes([], before, after))
    except ValueError as exc:  # nothing stored, or changes to it could be read two ways
        logger.info("draft %s is shown whole: %s", name, exc)
        changes = ""
    if changes and len(changes) < len(compact):
        return f"### {name} (changes against the stored file of this name, one per line)\n{changes}"
    return f"### {name}\n{compact}"


def _record_changes(name: str, stored: str, drafted: str) -> str:
    """A requirement record as the fields that differ from the stored one."""
    try:
        before, after = yaml.safe_load(stored), yaml.safe_load(drafted)
        changed = {key: value for key, value in after.items()
                   if key == "id" or key not in before or repr(before[key]) != repr(value)}
        removed = sorted(set(before) - set(after))
    except (yaml.YAMLError, ValueError, AttributeError, TypeError) as exc:
        logger.warning("draft %s is shown whole: %s", name, exc)
        return f"### {name}\n{drafted}"
    note = f"; removed: {', '.join(removed)}" if removed else ""
    text = yaml.safe_dump(changed, sort_keys=False, allow_unicode=True, width=1000)
    return (f"### {name} (only the fields that differ from the handed record of this id{note})"
            f"\n{text}")


def _shown_drafts(state: PlanningState, stage: str) -> str:
    """The stage's drafts as a revising author is sent them: each once, what its inputs
    already hold (the handed record, the stored product-truth file) left out."""
    root = Path(state["workspace"])
    handed = not (routing.STAGES[stage].truth_need or stage in ("po", "ba"))
    shown = []
    for name, text in sorted(state["proposals"].items()):
        if name.endswith(".json"):
            stored = workspace.read_text(root / workspace.TRUTH_ROOT / name)
            shown.append(_json_changes(name, stored or "", text))
            continue
        path = workspace.find_record(root, name.removesuffix(".yaml")) if handed else None
        stored = workspace.read_text(path) if path else None
        shown.append(_record_changes(name, stored, text) if stored else f"### {name}\n{text}")
    return "\n\n".join(shown)


def design_prepass(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Code step: the file facts the test designer is given."""
    root = Path(state["workspace"])
    ids = ",".join(sorted(assignments.handed_ids(state, stage)))
    answer = runtime.run_code_step(env.install_root / _PRE_PASS, [
        "--ids", ids, "--repo-root", str(root),
        "--store-root", str(root / workspace.AC_ROOT)], cwd=root)
    if answer.exit_code != 0 or not isinstance(answer.answer, dict):
        raise StageStop(
            "design_prepass", kind="step_answer", code="pre_pass_failed",
            remedy=f"the design pre-pass gave no report: {answer.stderr.strip()[-600:]}",
            step_answer=answer.stdout)
    path = env.drafts(state) / "pre-pass.json"
    workspace.write_text(path, json.dumps(answer.answer))
    runtime.record_step(env.store, env.run_id, "design_prepass", "code")
    return {"pre_pass": path.relative_to(root).as_posix()}


def author(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Model step: the stage's specialist proposes its files.

    A draft that failed its check is asked for again as a new attempt, with the findings; one
    the person handed back, with the stage's drafts and the person's feedback. An analyst
    without a flow is also told the room under its parent, the technical planner the files a
    search found for its records. An answer that is still "unsettled" after its repeat goes to the
    gate with the reason (gate_steps), where it cannot be approved.
    """
    node = f"author_{stage}"
    again = state.get("redraft") or {}
    if again.get("stage") != stage:
        again = {}
    attempt = again.get("attempt", 1)
    done = runtime.completed_step(env.store, env.run_id, node, attempt)
    fields = {} if done else assignments.inputs(env, state, stage)
    keys: tuple[str, ...] = _AUTHOR_KEYS
    context: dict[str, Any] = dict(state)
    if stage == "ba" and not done and not fields.get("flow"):
        keys = (*keys, "parent_room")
        context["parent_room"] = preflight.parent_room(env, state, fields["parent"], node)
    if stage == "itpo" and not done:
        keys = (*keys, "file_proposals")
        context["file_proposals"] = file_proposals.proposals(
            Path(state["workspace"]), assignments.handed_ids(state, stage))
    if state.get("feedback"):
        keys = (*keys, "feedback")
    if again.get("findings"):
        keys = (*keys, "check_findings")
        context["check_findings"] = again["findings"]
    if state.get("feedback"):
        keys = (*keys, "proposals")  # last: the prompt sets the drafts apart from here on
        context["proposals"] = _shown_drafts(state, stage)
    output = (done.output or {}) if done else models.run(
        env, cast(PlanningState, context), node, routing.STAGES[stage].role, keys, fields, attempt)
    folder = Path(output["output_dir"])
    proposals = {name: workspace.read_text(folder / name)
                 for name in output["payload"]["files"]}
    return {"proposals": proposals, "draft_dir": str(folder),
            "notes": list(output["payload"].get("anomalies") or []),
            "unsettled": output.get("unsettled", "")}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: The planner is sent file proposals. (#DK-900d-1-vii)
# - 2026-12-31 [python-coder]: An author's notes, and what only a person can settle, are kept for
#   the gate. (#DK-900d-2-vii) (#DK-900d-1-viii)
# - 2026-12-29 [python-coder]: A flowless analyst is told the room under its parent. (#DK-900d-1-iii)
# - 2026-12-27 [python-coder]: Each change is named by its path and ids, not by line hunks. (#DK-900d-3)
# - 2026-12-27 [python-coder]: Drafts are sent once, unescaped, as changes where an input holds them. (#DK-900d-3)
# - 2026-12-27 [python-coder]: An edit starts from the drafts and the feedback. (#DK-900d-3)
# - 2026-12-25 [python-coder]: Pre-pass and author steps. (#DK-900d-1)
# ====================================================================
