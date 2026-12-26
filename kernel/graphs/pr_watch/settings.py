"""
MODULE: kernel.graphs.pr_watch.settings
GOAL: The GitHub account the project names for its pull requests (github_delivery.account).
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

from kernel.graphs.pr_watch.pull_request import PullRequestUnreadable

logger = logging.getLogger(__name__)

_SECONDS = 30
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


def delivery_account(install_root: Path) -> str | None:
    """Return the account github_delivery names, or None when it names none.

    Args:
        install_root: The deployed .leafcutter install root.

    Raises:
        PullRequestUnreadable: If the configuration cannot be read or is not valid.
    """
    # -I: nothing is imported from the current directory, which may be a run's workspace.
    command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", _ASK,
               str(install_root / "scripts"), str(install_root.parent)]
    try:
        done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=_SECONDS, check=False)
        answer = json.loads(done.stdout) if done.returncode == 0 else {
            "error": (done.stderr.strip().splitlines() or ["no output"])[-1]}
        if "error" not in answer:
            return answer["account"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        logger.warning("cannot read the account settings: %s", exc)
        message = f"the account settings cannot be read: {exc}"
        raise PullRequestUnreadable(message) from exc
    message = f"the account settings cannot be read: {answer['error']}"
    raise PullRequestUnreadable(message)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The account of the pull-request reading. (#DK-900b-1-i)
# ====================================================================
