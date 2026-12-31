"""
MODULE: unit_tests/scripts/open_pr/contract/_bo4500c_1_support.py
GOAL: Fixtures for the BO-4500c-1-i and BO-4500c-1-iii tests of the shared review step
    templates/scripts/open_pr.py: a gh wrapper that lets chosen calls misbehave (print a truncated
    document, ask a question, record its environment and stdin) and delegates every other call to the
    rich fake gh of review/_bo4500c_4_support; a git wrapper whose push never replies and leaves a
    grandchild holding the pipe; a PATH without any gh; and runners that hand the step an open or a
    sentinel stdin. Nothing here is production code.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "review"))

import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

QUESTION = "could not prompt: which remote should gh use for this repository?"

_WRAPPED_GH = r'''#!{python}
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
rules = json.load(open(os.path.join(here, "gh_rules.json")))
argv = sys.argv[1:]
rule = rules.get(" ".join(argv[:2]))
inner = os.path.join(here, "gh_inner")
if rule is None or "delay" in rule:
    time.sleep((rule or {{}}).get("delay", 0))
    os.execv(inner, [inner] + argv)
if "truncate_to" in rule:
    real = subprocess.run([inner] + argv, capture_output=True, text=True, check=False)
    sys.stdout.write(real.stdout[: rule["truncate_to"]])
    sys.exit(0)
if "print" in rule:
    sys.stdout.write(rule["print"])
    sys.exit(0)
if "ask" in rule:
    seen = {{"GH_PROMPT_DISABLED": os.environ.get("GH_PROMPT_DISABLED"),
             "GIT_TERMINAL_PROMPT": os.environ.get("GIT_TERMINAL_PROMPT"), "stdin": sys.stdin.read()}}
    with open(rule["record"], "w") as fh:
        json.dump(seen, fh)
    sys.stderr.write(rule["ask"] + "\n")
    sys.exit(rule.get("exit", 1))
'''

_FAILING_PUSH_GIT = r'''#!{python}
import os, sys
if sys.argv[1:2] == ["push"]:
    sys.stderr.write({text!r} + "\n")
    sys.exit({code})
os.execv({real_git!r}, [{real_git!r}] + sys.argv[1:])
'''

_HANGING_GIT = r'''#!{python}
import os, subprocess, sys, time
if sys.argv[1:2] == ["push"]:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    with open({pidfile!r}, "w") as fh:
        fh.write(str(child.pid))
    time.sleep(120)
os.execv({real_git!r}, [{real_git!r}] + sys.argv[1:])
'''


def _write_tool(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def wrap_gh(world: S.World, **rules: dict) -> S.World:
    """Put a wrapper in front of the world's (rich) gh; *rules* maps "pr list"-style keys to misbehaviours."""
    gh = world.bin / "gh"
    if not (world.bin / "gh_inner").exists():
        gh.rename(world.bin / "gh_inner")
    _write_tool(gh, _WRAPPED_GH.format(python=sys.executable))
    (world.bin / "gh_rules.json").write_text(json.dumps({k.replace("_", " "): v for k, v in rules.items()}))
    return world


def hang_on_push(world: S.World) -> Path:
    """A git whose push never replies and leaves a grandchild alive; the grandchild's pid file is returned."""
    pidfile = world.root / "grandchild.pid"
    _write_tool(world.bin / "git", _HANGING_GIT.format(python=sys.executable, real_git=world.real_git,
                                                         pidfile=str(pidfile)))
    return pidfile


def fail_push(world: S.World, text: str, code: int) -> None:
    """A git whose push prints *text* on stderr and exits *code*; everything else is the real git."""
    _write_tool(world.bin / "git", _FAILING_PUSH_GIT.format(python=sys.executable, real_git=world.real_git,
                                                              text=text, code=code))


def env_without_gh(world: S.World) -> dict[str, str]:
    """An environment whose PATH holds git and ssh wrappers and no gh at all."""
    bare = world.root / "bin_without_gh"
    bare.mkdir()
    for name in ("git", "ssh"):
        shutil.copy(world.bin / name, bare / name)
    env = world.env()
    env["PATH"] = str(bare)
    return env


def alive(pid: int) -> bool:
    """True while process *pid* exists (a zombie of another parent counts as gone after a brief wait)."""
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        time.sleep(0.1)
    return True


def run_with_stdin(world: S.World, stdin_fd: int, *, env: dict[str, str] | None = None,
                   script: Path = S.STEP_SCRIPT, timeout: float = 60) -> tuple[subprocess.CompletedProcess, float]:
    """Run the real step with *stdin_fd* as its standard input; returns (result, wall-clock seconds)."""
    started = time.monotonic()
    done = subprocess.run(world.argv(script), cwd=world.workspace, env=env or world.env(), capture_output=True,
                          text=True, check=False, timeout=timeout, stdin=stdin_fd)
    return done, time.monotonic() - started


def timed_run(world: S.World, *, script: Path, env: dict[str, str] | None = None) -> tuple[dict, float]:
    """The step's answer and the wall-clock seconds the whole call took."""
    started = time.monotonic()
    done = world.run(script=script, env=env)
    return S.answer_of(done), time.monotonic() - started


def rich(tmp_path: Path, name: str, **state) -> S.World:
    """The rich fake world of the BO-4500c-4 tests (workspace on the feature branch, two commits ahead)."""
    return F.rich_world(tmp_path, name, **state)
