"""
MODULE: kernel.graphs.pr_watch.settings
GOAL: What github_delivery says about the pull request of a run: the account, and how often
    its checks are looked at (github_delivery.checks_interval_seconds).
BUSINESS CONTEXT: DK-900e-1-iii / BO-4500c-2. A configuration that cannot be read never
    means "no account named".
ARCHITECTURE: Asks the install's own scripts/open_pr_config.py in a child process (the kernel
    imports no code from a path), so the file is found and checked as the shared review step
    does it, with no second copy of those rules. The file is the one of the project the
    install belongs to, never of a run's workspace.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import subprocess
import sys
from typing import Any

from kernel.graphs.pr_watch.pull_request import PullRequestUnreadable

logger = logging.getLogger(__name__)

_SECONDS = 30
_INTERVAL_KEY = "checks_interval_seconds"
DEFAULT_INTERVAL_SECONDS = 60
_MIN_INTERVAL_SECONDS = 10
#: Run by the child with the install's scripts folder and the project folder as arguments.
_ASK = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import open_pr_config as config
try:
    found = config.read_delivery(Path(sys.argv[2]), config.load_contract())
    answer = {"account": found["account"]}
except config.StepError as exc:
    answer = {"error": exc.reason}
print(json.dumps(answer))
"""
#: The same file, found the same way, read for the whole github_delivery value.
_ASK_DELIVERY = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import open_pr_config as config
try:
    places = config.load_contract()["install_config"]
    path = config.find_install_config(Path(sys.argv[2]), places)
    data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    answer = {"delivery": data.get("github_delivery")}
except config.StepError as exc:
    answer = {"error": exc.reason}
print(json.dumps(answer))
"""


def _ask(install_root: Path, script: str, key: str) -> Any:
    """Run one question to the install's configuration reader and return its answer.

    Raises:
        PullRequestUnreadable: If the configuration cannot be read or is not valid.
    """
    # -I: nothing is imported from the current directory, which may be a run's workspace.
    command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", script,
               str(install_root / "scripts"), str(install_root.parent)]
    try:
        done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=_SECONDS, check=False)
        answer = json.loads(done.stdout) if done.returncode == 0 else {
            "error": (done.stderr.strip().splitlines() or ["no output"])[-1]}
        if "error" not in answer:
            return answer[key]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        logger.warning("cannot read the delivery settings: %s", exc)
        message = f"the {key} settings cannot be read: {exc}"
        raise PullRequestUnreadable(message) from exc
    message = f"the {key} settings cannot be read: {answer['error']}"
    raise PullRequestUnreadable(message)


def delivery_account(install_root: Path) -> str | None:
    """Return the account github_delivery names, or None when it names none.

    Args:
        install_root: The deployed .leafcutter install root.

    Raises:
        PullRequestUnreadable: If the configuration cannot be read or is not valid.
    """
    return _ask(install_root, _ASK, "account")


def checks_interval(install_root: Path) -> tuple[int, str | None]:
    """Return the seconds between two looks and what is wrong with the setting, if anything.

    Args:
        install_root: The deployed .leafcutter install root.
    """
    try:
        delivery = _ask(install_root, _ASK_DELIVERY, "delivery")
    except PullRequestUnreadable as exc:
        logger.warning("using the default interval: %s", exc)
        return DEFAULT_INTERVAL_SECONDS, str(exc)
    if delivery is None:
        return DEFAULT_INTERVAL_SECONDS, None
    if not isinstance(delivery, dict):
        problem = f"github_delivery holds {json.dumps(delivery)}, expected an object"
    else:
        value = delivery.get(_INTERVAL_KEY)
        if value is None:
            return DEFAULT_INTERVAL_SECONDS, None
        whole = type(value) is int or (type(value) is float and value.is_integer())
        if whole and value >= _MIN_INTERVAL_SECONDS:
            return int(value), None
        problem = (f"github_delivery.{_INTERVAL_KEY} holds {json.dumps(value)}, expected whole "
                   f"seconds, at least {_MIN_INTERVAL_SECONDS}")
    logger.warning("using the default interval: %s", problem)
    return DEFAULT_INTERVAL_SECONDS, problem


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The account of the pull-request reading. (#DK-900b-1-i)
# - 2026-12-26 [python-coder]: The interval of the watching. (#DK-900e-1-iii)
# ====================================================================
