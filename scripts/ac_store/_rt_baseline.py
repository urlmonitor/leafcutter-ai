"""
MODULE: scripts/ac_store/_rt_baseline.py
GOAL: Make a private checkout of a base ref so the step can run the same selection at
    the base (TQ-700b-1).
BUSINESS CONTEXT: A before-and-after comparison needs the base run made the same way as
    the current one, without touching the user's working tree.
ARCHITECTURE: ``checkout_base`` exports the ref's tree with ``git archive`` (argument
    list, no shell) and extracts it into a destination directory. A ref or repository
    that cannot be exported raises ``RequestError`` with reason request_invalid.
    Registered in AC_STORE_DEPLOY_MAP (scripts/build_phases_ac_store.py).
"""

from __future__ import annotations

import io
import logging
import subprocess
import tarfile
from pathlib import Path

from _rt_request import RequestError

logger = logging.getLogger("run_tests")


def checkout_base(root: Path, ref: str, dest: Path) -> None:
    """Export the tree of *ref* (as seen from *root*) into *dest*."""
    try:
        proc = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", ref],
                              capture_output=True, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("git archive could not run: %s", exc)
        raise RequestError("request_invalid", f"invalid request: cannot read base ref {ref}: {exc}") from exc
    if proc.returncode != 0:
        text = proc.stderr.decode("utf-8", "replace").strip()
        raise RequestError("request_invalid", f"invalid request: base ref {ref} is not readable: {text}")
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tar:
            tar.extractall(dest, filter="data")
    except (OSError, tarfile.TarError) as exc:
        logger.warning("cannot extract base ref %s: %s", ref, exc)
        raise RequestError("request_invalid", f"invalid request: cannot extract base ref {ref}: {exc}") from exc
