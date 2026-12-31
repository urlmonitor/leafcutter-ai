"""
MODULE: kernel.graphs.planning.models
GOAL: The one way a node of the planning graph runs its model step.
BUSINESS CONTEXT: DK-900d-1 / DK-900b-2. Each model step starts fresh from named state keys
    within its allowance, in its own draft folder.
ARCHITECTURE: Wraps runtime.run_model_step_once; the specialist runs through
    kernel.standalone_agent.graph_node. A refused assignment, provider or output becomes a
    StageStop naming the node.
"""

from __future__ import annotations

from contextvars import Context
import logging
from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.model_step import ModelStep, load_step_settings
from kernel.graphs.model_step_settings import ModelStepSettingsError
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import DRAFTS, PlanningState, RunEnv
from kernel.graphs.planning.workspace import write_text
from kernel.standalone_agent.errors import (
    AdmissionError,
    OutputRejectedError,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)

#: What every specialist of the route is granted. It reads inside its workspace only, proposes
#: files and runs nothing.
_POLICY = {"read_roots": ["."], "write_mode": "proposal-only"}
_LIMITS = {"reads": 20000, "tokens": 400000, "seconds": 900}
_REFUSALS: dict[type[Exception], tuple[str, str]] = {
    AdmissionError: ("admission", "assignment_refused"),
    ProviderUnavailableError: ("provider_unavailable", "provider_unavailable"),
    OutputRejectedError: ("output_rejected", "output_rejected"),
}


def _output_dir(env: RunEnv, state: PlanningState, node_id: str) -> Path:
    """Return a folder no earlier attempt of this node has used."""
    base = env.drafts(state) / node_id
    number = 1
    while (base / f"attempt-{number}").exists():
        number += 1
    return base / f"attempt-{number}"


def _for_a_person(exc: OutputRejectedError, folder: Path) -> dict[str, Any] | None:
    """The output of an answer that only a person can complete, its files in the draft folder;
    None for every other refusal."""
    if exc.unsettled is None:
        return None
    files = exc.unsettled["files"]
    for name, text in files.items():
        write_text(folder / name, text)
    return {"payload": {"files": list(files), "anomalies": exc.unsettled["anomalies"]},
            "output_dir": str(folder), "unsettled": str(exc)}


def run(
    env: RunEnv, state: PlanningState, node_id: str, role: str, keys: tuple[str, ...],
    inputs: dict[str, Any], attempt: int = 1,
) -> dict[str, Any]:
    """Run one model step of the route.

    Args:
        env: The drive.
        state: The run's state.
        node_id: The node.
        role: The specialist.
        keys: The state keys its starting context is built from.
        inputs: The role's own assignment fields.
        attempt: Which wanted run of the node this is.

    Returns:
        dict: The recorded step's output: the answer (payload) and the draft folder (output_dir).
            With "unsettled", the reason, when the repeated answer still lacks what only a person
            can supply; both calls then stand in the record as failed.

    Raises:
        StageStop: If the assignment, the provider or the output was refused.
        ModelStepStopped: If the context is over the step's allowance.
    """
    root = Path(state["workspace"])
    write_text(root / DRAFTS / ".gitignore", "*\n")
    settings_file = state.get("settings_file")
    folder = _output_dir(env, state, node_id)
    assignment = {"role": role, **inputs, "role_policy": dict(_POLICY), "limits": dict(_LIMITS)}
    try:
        # In an empty context: the specialist's one-node graph would otherwise join the
        # planning graph's checkpoint and replay an old answer instead of being called.
        step = Context().run(
            runtime.run_model_step_once, ModelStep(node_id, keys, assignment), state,
            settings=load_step_settings(
                node_id, Path(settings_file) if settings_file else None,
                revising="feedback" in keys),
            run_store=env.store, run_id=env.run_id, workspace=root,
            install_root=env.install_root, output_dir=folder,
            attempt=attempt)
    except ModelStepSettingsError as exc:  # changed since the run was started
        logger.warning("run %s: settings of %s: %s", env.run_id, node_id, exc)
        raise StageStop(node_id, kind="admission", code="model_settings_unreadable",
                        remedy=f"the model step settings cannot be read: {exc}") from exc
    except (AdmissionError, ProviderUnavailableError, OutputRejectedError) as exc:
        logger.warning("run %s: %s of node %s: %s", env.run_id, type(exc).__name__, node_id, exc)
        asked = _for_a_person(exc, folder) if isinstance(exc, OutputRejectedError) else None
        if asked is not None:
            return asked
        kind, code = _REFUSALS[type(exc)]
        raise StageStop(node_id, kind=kind, code=code, remedy=f"{role}: {exc}") from exc
    else:
        return step.output or {}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: An answer a person can complete does not end the run. (#DK-900d-1-viii)
# - 2026-12-28 [python-coder]: Unusable settings of a continued run are a refusal. (#DK-900b-2-iii)
# - 2026-12-27 [python-coder]: A revising step has its revision allowance. (#DK-900d-3)
# - 2026-12-26 [python-coder]: A refusal that is not already recorded had no model call.
#   (#DK-900c-1-i)
# - 2026-12-25 [python-coder]: One model-step call for the route. (#DK-900d-1)
# - 2026-12-25 [python-coder]: A step run again replayed the checkpointed answer; the model
#   step runs in an empty context. (#DK-900d-1)
# ====================================================================
