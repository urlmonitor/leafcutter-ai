#!/usr/bin/env python3
"""
MODULE: sync_step_config
GOAL: Load and validate config/sync_step.json, the one place the catch-up step's answer
    vocabulary (answer_version, statuses, answer keys with their empty values, reason-code
    families, caller actions, check-source locations) lives, and compose answers from it.
BUSINESS CONTEXT: BO-4500d-1 keeps the vocabulary out of code so extending it is an edit to
    one data file; the step and the answer reader both read it here, so they cannot disagree.
    A missing or malformed file is refused, never papered over with a built-in list.
ARCHITECTURE: Stdlib only; the structure is validated by hand (config/sync_step.schema.json
    is the published form and is not deployed). Lookup order: <scripts>/../config (deployed
    install), then <scripts>/../../config (source tree). Raises ConfigError; imports nothing
    from the step.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500d-1]: Created, mirroring commit_step_config.py.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

FILE_NAME = "sync_step.json"
_LIST_KEYS = ("statuses", "success_statuses", "check_source_locations")
_OBJECT_KEYS = ("status_families", "answer_keys", "reason_codes", "caller_actions")


class ConfigError(Exception):
    """The config file is missing, unreadable or structurally invalid."""

    def __init__(self, subject: str, problem: str) -> None:
        super().__init__(f"{subject} {problem}")


def _candidates() -> list[Path]:
    """Config files to try in order: deployed layout first, then the source tree."""
    here = Path(__file__).resolve().parent
    return [here.parent / "config" / FILE_NAME, here.parent.parent / "config" / FILE_NAME]


def _is_str_list(value: object) -> bool:
    """True for a list holding only non-empty strings."""
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def _check_version(config: dict) -> None:
    """Refuse a missing, non-integer, boolean or sub-1 answer_version."""
    version = config.get("answer_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ConfigError("answer_version", "must be an integer of at least 1")


def _check_lists(config: dict) -> None:
    """Refuse a list key that is not a list of non-empty strings, or empty statuses."""
    for key in _LIST_KEYS:
        if not _is_str_list(config.get(key)):
            raise ConfigError(key, "must be a list of non-empty strings")
    if not config["statuses"]:
        raise ConfigError("statuses", "must not be empty")


def _check_objects(config: dict) -> None:
    """Refuse an object key that is not an object, or an empty answer_keys."""
    for key in _OBJECT_KEYS:
        if not isinstance(config.get(key), dict):
            raise ConfigError(key, "must be an object")
    if not config["answer_keys"]:
        raise ConfigError("answer_keys", "must not be empty")


def validate(config: object) -> dict:
    """Return *config* when structurally valid, else raise ConfigError saying why."""
    if not isinstance(config, dict):
        raise ConfigError("config", "must hold one JSON object")
    _check_version(config)
    _check_lists(config)
    _check_objects(config)
    _check_reason_maps(config)
    return config


def _check_reason_maps(config: dict) -> None:
    """Refuse malformed reason_codes families and status_families naming unknown families."""
    for family, codes in config["reason_codes"].items():
        if not _is_str_list(codes):
            raise ConfigError(f"reason_codes.{family}", "must be a list of non-empty strings")
    for status, families in config["status_families"].items():
        if not _is_str_list(families) or any(f not in config["reason_codes"] for f in families):
            raise ConfigError(f"status_families.{status}", "must name configured reason_codes families")


def load() -> dict:
    """Read and validate the config; every failure becomes a ConfigError naming the file."""
    found = next((p for p in _candidates() if p.is_file()), None)
    if found is None:
        looked = ", ".join(str(p) for p in _candidates())
        raise ConfigError(FILE_NAME, f"not found (looked at: {looked})")
    try:
        text = found.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(str(found), f"cannot be read: {exc}") from exc
    try:
        return validate(json.loads(text))
    except ValueError as exc:  # json.JSONDecodeError is a ValueError
        raise ConfigError(str(found), f"is not valid JSON: {exc}") from exc
    except ConfigError as exc:
        raise ConfigError(str(found), f"is invalid: {exc}") from exc


def all_codes(config: dict) -> list[str]:
    """Every configured reason code, across all families."""
    return [code for codes in config["reason_codes"].values() for code in codes]


def allowed_codes(config: dict, status: str) -> list[str]:
    """Reason codes a *status* answer may carry, per the config's status families."""
    return [code for family in config["status_families"].get(status, []) for code in config["reason_codes"][family]]


def family_of(config: dict, code: str) -> str | None:
    """The family a configured code belongs to, or None."""
    return next((family for family, codes in config["reason_codes"].items() if code in codes), None)


def caller_action(config: dict, code: str) -> str:
    """Caller action for a code: its own entry, else its family's, else stop."""
    actions = config["caller_actions"]
    if code in actions:
        return actions[code]
    return actions.get(family_of(config, code) or "", "stop")


def blank_answer(config: dict) -> dict:
    """A fresh answer holding every configured key at its empty value."""
    answer = copy.deepcopy(config["answer_keys"])
    answer["answer_version"] = config["answer_version"]
    return answer
