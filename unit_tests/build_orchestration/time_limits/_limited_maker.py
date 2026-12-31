"""
MODULE: unit_tests/build_orchestration/time_limits/_limited_maker.py
GOAL: Run the DEPLOYED workspace maker, as its own process, with chosen steps cut by their time limit.
BUSINESS CONTEXT: BO-4300c-2-iii. The real limits are 15 to 900 seconds; no test may wait for them.
ARCHITECTURE: A small ``worktree.py`` beside a ``spec.json`` stands in for the maker's script file. It
    puts the deployed scripts folder on ``sys.path``, wraps ``subprocess.run`` and calls the deployed
    ``worktree.main`` with the real arguments. A step named in the spec is either cut at once, with the
    limit the maker itself asked for, or really run under a tiny limit (``seconds``). Every cut is logged,
    so a test can prove that it happened. Everything else the maker runs is untouched.

NOT a test file itself (leading underscore).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from unit_tests.build_orchestration._workspace_maker_fixtures import deployed_maker_path

_SCRIPT = r'''
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "spec.json").read_text(encoding="utf-8"))
sys.path.insert(0, SPEC["scripts"])
real = subprocess.run


def run(cmd, *args, **kwargs):
    words = [str(word) for word in cmd]
    for cut in SPEC["cuts"]:
        if not all(any(word.replace("\\", "/").endswith(want) for word in words) for want in cut["has"]):
            continue
        with open(HERE / "cuts.log", "a", encoding="utf-8") as log:
            log.write(" ".join(words) + "\n")
        if cut.get("error"):
            raise OSError(cut["error"])
        if cut.get("seconds") is None:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        kwargs["timeout"] = cut["seconds"]
    return real(cmd, *args, **kwargs)


subprocess.run = run
import worktree
sys.exit(worktree.main(sys.argv[1:]))
'''


class LimitedMaker:
    """An install folder whose ``scripts/worktree.py`` is the deployed maker with chosen steps cut."""

    def __init__(self, folder: Path) -> None:
        """Write the stand-in script; no step is cut until :meth:`cut` names one."""
        self.install_root = folder / "limited-install"
        self.scripts = self.install_root / "scripts"
        self.scripts.mkdir(parents=True)
        self.path = self.scripts / "worktree.py"
        self.path.write_text(_SCRIPT, encoding="utf-8", newline="\n")
        self.cut()

    def cut(self, *cuts: dict[str, Any]) -> None:
        """Set which steps are cut from now on.

        Args:
            cuts: Each ``{"has": [word endings of the command]}``, optionally with ``seconds`` (really run
                it under that limit) or ``error`` (it cannot be launched at all).
        """
        spec = {"scripts": str(deployed_maker_path().parent), "cuts": list(cuts)}
        (self.scripts / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        (self.scripts / "cuts.log").unlink(missing_ok=True)

    def cut_commands(self) -> list[str]:
        """The commands that were cut since the last :meth:`cut`."""
        log = self.scripts / "cuts.log"
        return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
