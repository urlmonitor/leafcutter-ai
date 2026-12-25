"""
MODULE: kernel.graphs.model_step_settings
GOAL: Read the settings of one model step: allowance, provider, model tier and overhead.
BUSINESS CONTEXT: DK-900b-2 / ADR-084 section 2.3. The allowance, provider and tier are
    configuration, never constants in code.
ARCHITECTURE: model_steps.json beside this module holds the shipped defaults; an override file
    has the same shape and may set any part of it. Later layers win: shipped default, shipped
    step, override default, override step. Unknown keys are refused, so a mistyped one cannot
    silently leave a default in force. The model tier is recorded on the step only: no provider
    adapter takes a model choice yet, so it is not applied.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, ValidationError

logger = logging.getLogger(__name__)

DEFAULTS_FILE = Path(__file__).with_name("model_steps.json")


class ModelStepSettingsError(ValueError):
    """A model step settings file cannot be used."""

    def __init__(self, source: str, detail: str) -> None:
        """Build the message from the file or step and what is wrong with it."""
        super().__init__(f"model step settings {source}: {detail}")


class IncompleteStepSettings(ModelStepSettingsError):
    """The merged files leave a setting of the step unset."""

    def __init__(self, step_id: str, detail: str) -> None:
        """Build the message from the step and the missing setting."""
        super().__init__(f"of step {step_id}", detail)


class _Layer(BaseModel):
    """The settings one level of a file may set."""

    model_config = ConfigDict(extra="forbid", strict=True)

    allowance_tokens: int | None = Field(default=None, gt=0)
    provider: str | None = Field(default=None, min_length=1)
    model_tier: str | None = Field(default=None, min_length=1)


class _SettingsFile(BaseModel):
    """The shape of a settings file."""

    model_config = ConfigDict(extra="forbid", strict=True)

    comment: str | None = Field(default=None, alias="_comment")
    default: _Layer = Field(default_factory=_Layer)
    steps: dict[str, _Layer] = Field(default_factory=dict)
    provider_overhead_tokens: dict[str, NonNegativeInt] = Field(default_factory=dict)


@dataclass(frozen=True)
class StepSettings:
    """What configuration says about one model step."""

    allowance_tokens: int
    provider: str
    model_tier: str
    overhead_tokens: int


def _read(path: Path) -> _SettingsFile:
    """Read and check one settings file."""
    try:
        return _SettingsFile.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValidationError) as exc:
        logger.warning("Unusable model step settings %s: %s", path, exc)
        raise ModelStepSettingsError(str(path), str(exc)) from exc


def load_step_settings(step_id: str, override: Path | None = None) -> StepSettings:
    """Return the settings of one step from the shipped defaults and an optional override.

    Args:
        step_id: The step's id in the route graph.
        override: A configuration file of the same shape as model_steps.json.

    Returns:
        StepSettings: The merged settings.

    Raises:
        ModelStepSettingsError: If a file cannot be read or is invalid, or a setting is
            missing after the merge.
    """
    files = [_read(DEFAULTS_FILE), *([_read(override)] if override else [])]
    merged: dict[str, Any] = {}
    overhead: dict[str, int] = {}
    for settings in files:
        for layer in (settings.default, settings.steps.get(step_id, _Layer())):
            merged.update(layer.model_dump(exclude_none=True))
        overhead.update(settings.provider_overhead_tokens)
    try:
        return StepSettings(
            overhead_tokens=overhead.get(str(merged.get("provider")), 0),
            **merged,  # the keys are the _Layer fields, checked above
        )
    except TypeError as exc:
        logger.warning("Incomplete model step settings for %s: %s", step_id, exc)
        raise IncompleteStepSettings(step_id, str(exc)) from exc


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: New module. (#DK-900b-2)
# - 2026-12-25 [python-coder]: model_steps.json now sets per-step allowances from the measured
#   prompts of this repository. (#DK-900b-2)
# - 2026-12-25 [python-coder]: implement, write_failing_tests, author_po and triage were raised
#   from measured real prompts. (#DK-900b-2)
# ====================================================================
