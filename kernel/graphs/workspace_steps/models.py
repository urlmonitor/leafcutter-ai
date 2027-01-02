"""
MODULE: kernel.graphs.workspace_steps.models
GOAL: The one way a step runs its model step and reads what was proposed.
BUSINESS CONTEXT: DK-900b-1 / DK-900b-2. Each model step starts fresh from named state keys.
    A role only proposes files; the route applies them.
ARCHITECTURE: Wraps runtime.run_model_step_once. A specialist may only publish inside its
    workspace and never under .leafcutter or .git, so it publishes into the self-ignoring
    .build-runs folder, which is moved into the run's own folder as soon as the step ends.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
from pathlib import Path
import shutil
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.model_step import ModelStep, load_step_settings
from kernel.graphs.model_step_settings import ModelStepSettingsError
from kernel.graphs.workspace_steps.env import DRAFTS, RunEnv, StageStop
from kernel.graphs.workspace_steps.tree import write_bytes
from kernel.standalone_agent.errors import (
    AdmissionError,
    OutputRejectedError,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)

_IGNORE_ALL = b"*\n"
_DRAFT = ".draft"
_POLICY = {"read_roots": ["."], "write_mode": "proposal-only"}
_LIMITS = {"reads": 20000, "tokens": 400000, "seconds": 900}
_REFUSALS: dict[type[Exception], tuple[str, str]] = {
    AdmissionError: ("admission", "assignment_refused"),
    ProviderUnavailableError: ("provider_unavailable", "provider_unavailable"),
    OutputRejectedError: ("output_rejected", "output_rejected"),
}


def draft_of(env: RunEnv, node: str, attempt: int, name: str) -> Path:
    """Return where the run keeps one file an attempt of a step proposed.

    The suffix keeps a proposed test out of the gates' scan for covers tags: the run's folder
    may lie inside the workspace.
    """
    return env.run_dir / "drafts" / node / f"attempt-{attempt}" / f"{name}{_DRAFT}"


def _as_draft(source: str, target: str) -> None:
    shutil.copy2(source, f"{target}{_DRAFT}")


def _publish_folder(env: RunEnv, workspace: Path, node: str, attempt: int) -> Path:
    """Return the empty folder the specialist publishes into, hidden from git."""
    if not (workspace / DRAFTS / ".gitignore").exists():
        write_bytes(workspace / DRAFTS / ".gitignore", _IGNORE_ALL)
    folder = workspace / DRAFTS / env.run_id / f"{node}-{attempt}"
    if folder.exists():  # left by an attempt of this run that did not finish
        shutil.rmtree(folder)
    return folder


def _collect(env: RunEnv, workspace: Path, node: str, attempt: int) -> None:
    """Move the published files out of the workspace and remove the run's draft folders."""
    root = workspace / DRAFTS
    own = root / env.run_id
    folder = own / f"{node}-{attempt}"
    try:
        if folder.is_dir():
            shutil.copytree(folder, env.run_dir / "drafts" / node / f"attempt-{attempt}",
                            copy_function=_as_draft, dirs_exist_ok=True)
        if own.is_dir():
            shutil.rmtree(own)
        if root.is_dir() and [item.name for item in root.iterdir()] == [".gitignore"] \
                and (root / ".gitignore").read_bytes() == _IGNORE_ALL:
            shutil.rmtree(root)
    except OSError as exc:
        logger.warning("run %s: cannot move the drafts of %s: %s", env.run_id, node, exc)
        raise StageStop(node, kind="workspace", code="drafts_not_moved",
                        remedy=f"the drafts in {folder} cannot be moved: {exc}") from exc


def run(
    env: RunEnv, state: Mapping[str, Any], node: str, role: str, keys: tuple[str, ...],
    inputs: Mapping[str, Any], *, attempt: int = 1,
) -> dict[str, Any]:
    """Run one model step, or return what its completed attempt answered.

    Args:
        env: The drive.
        state: The run's state.
        node: The node.
        role: The specialist.
        keys: The state keys its starting context is built from.
        inputs: The role's own assignment fields.
        attempt: Which wanted run of the node this is.

    Returns:
        dict: The role's output payload.

    Raises:
        StageStop: If the assignment, the provider or the output was refused.
        ModelStepStopped: If the context is over the step's allowance.
    """
    workspace = Path(state["workspace"])
    done = runtime.completed_step(env.store, env.run_id, node, attempt)
    if done is None:
        settings_file = state.get("settings_file")
        assignment = {"role": role, **inputs, "role_policy": dict(_POLICY),
                      "limits": dict(_LIMITS)}
        try:
            done = runtime.run_model_step_once(
                ModelStep(node, keys, assignment), state,
                settings=load_step_settings(
                    node, Path(settings_file) if settings_file else None),
                run_store=env.store, run_id=env.run_id, workspace=workspace,
                install_root=env.install_root,
                output_dir=_publish_folder(env, workspace, node, attempt), attempt=attempt)
        except ModelStepSettingsError as exc:  # changed since the run was started
            logger.warning("run %s: settings of %s: %s", env.run_id, node, exc)
            raise StageStop(node, kind="admission", code="model_settings_unreadable",
                            remedy=f"the model step settings cannot be read: {exc}") from exc
        except (AdmissionError, ProviderUnavailableError, OutputRejectedError) as exc:
            logger.warning("run %s: %s of %s: %s", env.run_id, type(exc).__name__, node, exc)
            kind, code = _REFUSALS[type(exc)]
            raise StageStop(node, kind=kind, code=code, remedy=f"{role}: {exc}") from exc
        finally:  # no draft stays where a gate or hook would scan it
            _collect(env, workspace, node, attempt)
    else:  # its process may have died between saving the result and moving the drafts
        _collect(env, workspace, node, attempt)
    return dict((done.output or {}).get("payload") or {})


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: Unusable settings of a continued run are a refusal. (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: An adopted step's drafts are moved too. (#DK-900f-2)
# - 2026-12-26 [python-coder]: A refusal that is not already recorded had no model call.
#   (#DK-900c-1-i)
# - 2026-12-25 12:00 [python-coder]: Model-step call of the build route; drafts leave the workspace
#   at once. (#DK-900b-1)
# - 2026-12-25 15:00 [python-coder]: A step asked again replayed the checkpointed answer.
#   (#DK-900b-1)
# - 2026-12-25 18:00 [python-coder]: A kept draft test was found by the gates' scan, and a
#   rejected call's usage was lost. (#DK-900b-1)
# - 2026-12-25 22:00 [python-coder]: The model step detaches the specialist itself now; the
#   route's own empty context is dropped. (#DK-900b-1)
# - 2027-01-02 [python-coder]: Moved here from build_run, for the test block. (#DK-1300a-1)
# ====================================================================
