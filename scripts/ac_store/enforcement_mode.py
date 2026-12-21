"""
MODULE: enforcement_mode
GOAL: Resolve the test-gate enforcement mode (report-only, exclude-unbuilt or
    blocking) from explicit configuration only.
BUSINESS CONTEXT: TQ-100e rolls the AC-gated test enforcement out in stages so
    no project, including a consumer install, is silently promoted to a
    blocking gate.  The mode is chosen by an explicit setting; the only
    no-setting behaviour is the safe non-blocking default (report-only).
ARCHITECTURE: Pure resolver consumed once per session by
    ``scripts.ac_store.pytest_ac_enforcement``.  Source order: the
    ``LEAFCUTTER_TEST_ENFORCEMENT_MODE`` env var, then
    ``testing_quality.enforcement_mode`` in commit_guardian.json (path
    overridable with ``LEAFCUTTER_COMMIT_GUARDIAN_CONFIG``), then
    ``DEFAULT_MODE``.  An unrecognized value raises
    :class:`EnforcementModeError` naming the valid modes; it never falls back.
    The current date is never consulted.
DECISION HISTORY:
  - 2026-12-21 [python-coder]: Initial implementation. (TQ-100e-1)
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

VALID_MODES = ("report-only", "exclude-unbuilt", "blocking")
DEFAULT_MODE = "report-only"
ENV_VAR = "LEAFCUTTER_TEST_ENFORCEMENT_MODE"
CONFIG_ENV_VAR = "LEAFCUTTER_COMMIT_GUARDIAN_CONFIG"

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIGS = (
    _SCRIPTS_DIR / "commit_guardian" / "commit_guardian.json",
    _SCRIPTS_DIR.parent / "templates" / "scripts" / "commit_guardian" / "commit_guardian.json",
)


class EnforcementModeError(ValueError):
    """Raised when the configured enforcement mode is not one of the valid modes."""


def _validate(value: object, source: str) -> str:
    """Return *value* when it is a valid mode, else raise naming the valid modes.

    Args:
        value: The raw configured value.
        source: Human-readable origin (env var or config path) for the message.

    Returns:
        The validated mode string.

    Raises:
        EnforcementModeError: When *value* is not one of ``VALID_MODES``.
    """
    if value in VALID_MODES:
        return str(value)
    raise EnforcementModeError(
        f"Unrecognized test enforcement mode {value!r} from {source}; "
        f"valid modes are: {', '.join(VALID_MODES)}."
    )


def _default_config_path(env: Mapping[str, str]) -> Path | None:
    """Pick the guardian config path: env override, else first existing default."""
    override = env.get(CONFIG_ENV_VAR)
    if override:
        return Path(override)
    for candidate in _DEFAULT_CONFIGS:
        if candidate.is_file():
            return candidate
    return None


def _read_config_mode(path: Path | None) -> object | None:
    """Read ``testing_quality.enforcement_mode`` from *path*; None when unset.

    Args:
        path: Guardian config file, or None.

    Returns:
        The raw configured value, or None when the file or key is absent.
    """
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EnforcementModeError(
            f"Cannot read enforcement mode from {path}: {exc}. "
            f"Valid modes are: {', '.join(VALID_MODES)}."
        ) from exc
    section = data.get("testing_quality") if isinstance(data, dict) else None
    if not isinstance(section, dict):
        return None
    return section.get("enforcement_mode")


def resolve_enforcement_mode(
    env: Mapping[str, str] | None = None, config_path: Path | None = None
) -> str:
    """Resolve the active enforcement mode from explicit configuration.

    Args:
        env: Environment mapping (defaults to ``os.environ``).
        config_path: Guardian config file; when None the env override
            ``LEAFCUTTER_COMMIT_GUARDIAN_CONFIG`` or the default location is used.

    Returns:
        One of ``VALID_MODES``.

    Raises:
        EnforcementModeError: When a configured value is not a valid mode.
    """
    env = os.environ if env is None else env
    env_value = env.get(ENV_VAR)
    if env_value is not None:
        return _validate(env_value, f"environment variable {ENV_VAR}")
    path = config_path if config_path is not None else _default_config_path(env)
    configured = _read_config_mode(path)
    if configured is None:
        return DEFAULT_MODE
    return _validate(configured, f"testing_quality.enforcement_mode in {path}")
