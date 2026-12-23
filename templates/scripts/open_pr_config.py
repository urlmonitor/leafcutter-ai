#!/usr/bin/env python3
"""
MODULE: open_pr_config
GOAL: Everything the shared review step (open_pr.py) reads from files: its answer
    contract (config/open_pr_step.json), the answer composer that keeps every
    reason_code inside the family of its status, and the install configuration that
    names the GitHub account (the github_delivery key of skills_config.json).
BUSINESS CONTEXT: BO-4500c-1 / BO-4500c-2-ii. The step's vocabulary is data, and the
    account comes from the project's install configuration only. A configuration the
    step cannot read must never be taken to mean "no account named".
ARCHITECTURE: Stdlib only, no process calls. Lives beside open_pr.py in scripts/
    (source tree and deployed install alike). The contract is found beside the
    install (<scripts>/../config) or in the source tree (<scripts>/../../config).
    Failures are raised as StepError, which open_pr.py turns into the one answer.

DECISION HISTORY:
  - 2026-12-21 [python-coder/BO-4500c-1, BO-4500c-2-ii]: Created.
  - 2026-12-22 [BO-4500c-2-ii]: An unreadable enclosing install configuration now fails
    with step_config_unreadable instead of being skipped (review finding).
  - 2026-12-22 [python-coder/BO-4500c-4, BO-4500c-1-ii]: The bootstrap answer carries every
    answer key (null); the contract's shape is checked key by key like its schema; two contract
    keys added (emu_denial_marker, confirmation_interval_seconds); github_delivery.repository
    must be owner/name.
  - 2026-12-22 [python-coder/BO-4500c-1-ii]: Three additive keys (statuses, always_protected_branches,
    awaited_input_markers) are required and shape-checked; compose() accepts a status only when the
    file lists it. answer_version stays 1 (additive under the VERSIONING rule).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from pathlib import Path

logger = logging.getLogger("open_pr")

CONTRACT_NAME = "open_pr_step.json"
CONTRACT_ENV = "LEAFCUTTER_OPEN_PR_STEP_CONFIG"
_REQUIRED = ("answer_version", "answer_keys", "statuses", "status_families", "reason_codes",
             "cleared_environment_variables", "always_protected_branches", "awaited_input_markers",
             "emu_block_marker", "emu_denial_marker",
             "confirmation_attempts", "confirmation_interval_seconds",
             "step_time_limit_seconds", "install_config")
# The one vocabulary the code carries: the keys of the answer printed when the contract cannot be read.
_BOOTSTRAP_KEYS = ("status", "reason_code", "reason", "pr_number", "pr_url", "path_used", "head",
                   "base", "account", "detail", "answer_version")
_REPOSITORY = re.compile(r"^[^/\s]+/[^/\s]+$")


class StepError(Exception):
    """A refused or failed outcome: carries the answer's status, reason_code, reason and detail."""

    def __init__(self, status: str, code: str, reason: str, detail: str | None = None) -> None:
        super().__init__(reason)
        self.status = status
        self.code = code
        self.reason = reason
        self.detail = detail


def _candidates() -> list[Path]:
    """The contract files to try: the override alone, else beside the install, else the source tree."""
    override = os.environ.get(CONTRACT_ENV)
    if override:
        return [Path(override)]
    here = Path(__file__).resolve().parent
    return [here.parent / "config" / CONTRACT_NAME, here.parent.parent / "config" / CONTRACT_NAME]


def _is_number(value: object, low: float, *, inclusive: bool = True) -> bool:
    """A JSON number (never a boolean) above *low* (or equal to it when *inclusive*)."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and (value >= low if inclusive else value > low))


def _names(value: object) -> bool:
    """A list of non-empty strings."""
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def _places(value: object) -> bool:
    """The install_config block: derived file, config directories, file name."""
    return (isinstance(value, dict) and isinstance(value.get("derived"), str) and bool(value["derived"])
            and _names(value.get("directories")) and isinstance(value.get("file"), str) and bool(value["file"]))


# (key, test, wording): the contract's shape, the same rules as config/open_pr_step.schema.json.
_SHAPES = (
    ("answer_version", lambda v: _is_number(v, 1) and isinstance(v, int), "an integer of at least 1"),
    ("answer_keys", lambda v: isinstance(v, dict) and bool(v), "a non-empty object"),
    ("statuses", lambda v: _names(v) and bool(v), "a non-empty list of non-empty strings"),
    ("always_protected_branches", lambda v: _names(v) and bool(v), "a non-empty list of non-empty strings"),
    ("awaited_input_markers", lambda v: _names(v) and bool(v), "a non-empty list of non-empty strings"),
    ("status_families", lambda v: isinstance(v, dict) and all(_names(x) for x in v.values()),
     "an object of lists of strings"),
    ("reason_codes", lambda v: isinstance(v, dict) and all(_names(x) for x in v.values()),
     "an object of lists of strings"),
    ("cleared_environment_variables", _names, "a list of non-empty strings"),
    ("install_config", _places, "an object naming derived, directories and file"),
    ("emu_block_marker", lambda v: isinstance(v, str) and bool(v), "a non-empty string"),
    ("emu_denial_marker", lambda v: isinstance(v, str) and bool(v), "a non-empty string"),
    ("confirmation_attempts", lambda v: _is_number(v, 1) and isinstance(v, int), "an integer of at least 1"),
    ("confirmation_interval_seconds", lambda v: _is_number(v, 0), "a number of at least 0"),
    ("step_time_limit_seconds", lambda v: _is_number(v, 0, inclusive=False), "a number above 0"),
)


def _problem(data: object) -> str | None:
    """Why *data* is not a usable contract (structure only), or None when it is."""
    if not isinstance(data, dict):
        return "must hold one JSON object"
    missing = [key for key in _REQUIRED if key not in data]
    if missing:
        return "lacks " + ", ".join(missing)
    return next((f"{key} must be {want}" for key, test, want in _SHAPES if not test(data[key])), None)


def _unreadable(reason: str) -> None:
    """Log *reason* and raise it as failed + step_config_unreadable."""
    logger.warning("%s", reason)
    raise StepError("failed", "step_config_unreadable", reason)


def load_contract() -> dict:
    """Load and validate the contract once; an unusable file is failed + step_config_unreadable."""
    found = next((p for p in _candidates() if p.is_file()), None)
    if found is None:
        searched = ", ".join(str(p) for p in _candidates())
        _unreadable(f"{CONTRACT_NAME} not found (looked at: {searched})")
    try:
        data = json.loads(found.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # JSONDecodeError is a ValueError
        _unreadable(f"cannot use {found}: {exc}")
    problem = _problem(data)
    if problem:
        _unreadable(f"cannot use {found}: {problem}")
    return data


def allowed_codes(contract: dict, status: str) -> list[str]:
    """Every reason_code a *status* answer may carry, per the contract's families."""
    return [code for family in contract["status_families"].get(status, [])
            for code in contract["reason_codes"].get(family, [])]


def compose(contract: dict, status: str, fields: dict) -> dict:
    """The one answer object: every contract key at its empty value, then status, version, *fields*.

    A contract violation (unknown key, code outside its status's family) becomes
    failed + step_internal_error, visible to callers rather than passed through.
    """
    keys = contract["answer_keys"]
    unknown = [k for k in fields if k not in keys]
    code = fields.get("reason_code")
    if unknown:
        problem = f"answer key(s) not declared in the contract: {', '.join(unknown)}"
    elif status not in contract["statuses"]:
        problem = f"status {status!r} is not declared in the contract"
    elif (code is None) != (not allowed_codes(contract, status)) or (code and code not in allowed_codes(contract, status)):
        problem = f"reason_code {code!r} is not allowed for status {status!r}"
    else:
        problem = None
    if problem:
        logger.warning("contract violation: %s", problem)
        status, fields = "failed", {"reason_code": "step_internal_error", "reason": f"contract violation: {problem}"}
    answer = copy.deepcopy(keys)
    answer.update(status=status, answer_version=contract["answer_version"])
    answer.update(fields)
    return answer


def bootstrap_answer(error: StepError) -> dict:
    """The one answer the code carries: the contract itself could not be read, so answer_version is null."""
    answer = dict.fromkeys(_BOOTSTRAP_KEYS)
    answer.update(status=error.status, reason_code=error.code, reason=error.reason, detail=error.detail)
    return answer


def _read_json_object(path: Path) -> dict:
    """Read *path* as a JSON object; anything else is failed + step_config_unreadable naming it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("cannot read install configuration %s: %s", path, exc)
        raise StepError("failed", "step_config_unreadable", f"cannot read install configuration {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StepError("failed", "step_config_unreadable",
                        f"install configuration {path} does not hold a JSON object")
    return data


def _names_workspace(path: Path, workspace: Path) -> bool:
    """True when the enclosing install's configuration lists the workspace's directory as a package.

    An enclosing configuration that exists but cannot be read is failed +
    step_config_unreadable, never "does not name this workspace": otherwise an
    unreadable file would silently mean "no account named".
    """
    packages = _read_json_object(path).get("top_level_packages")
    return isinstance(packages, list) and workspace.name in packages


def find_install_config(workspace: Path, places: dict) -> Path | None:
    """The install configuration in the workspace maker's derivation order, or None when there is none.

    *places* is the contract's install_config block (derived file, config directories, file name):
    where the configuration lives is vocabulary, not code.
    """
    derived = workspace / places["derived"]
    if os.path.lexists(derived):
        return derived
    for name in places["directories"]:
        own = workspace / name / places["file"]
        if os.path.lexists(own):
            return own
    for name in places["directories"]:
        enclosing = workspace.parent / name / places["file"]
        if enclosing.is_file() and _names_workspace(enclosing, workspace):
            return enclosing
    logger.warning("no install configuration found under %s; no account named", workspace)
    return None


def read_delivery(workspace: Path, contract: dict) -> dict:
    """The github_delivery settings as {account, repository, source}; absent means names none."""
    path = find_install_config(workspace, contract["install_config"])
    result = {"account": None, "repository": None, "source": path}
    if path is None:
        return result
    block = _read_json_object(path).get("github_delivery")
    if block is None:
        return result
    if not isinstance(block, dict):
        raise StepError("refused", "policy_account_config_invalid",
                        f"install configuration {path}: key github_delivery holds {block!r}, expected an object")
    for key in ("account", "repository"):
        value = block.get(key)
        expected = _expected_form(key, value)
        if expected:
            raise StepError("refused", "policy_account_config_invalid",
                            f"install configuration {path}: key github_delivery.{key} holds {value!r}, "
                            f"expected {expected}")
        result[key] = value
    return result


def _expected_form(key: str, value: object) -> str | None:
    """What *value* of github_delivery.<key> should have been, or None when it is acceptable."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        return "a non-empty string"
    if key == "repository" and not _REPOSITORY.match(value):
        return "owner/name"
    return None
