"""
MODULE: unit_tests/workflows/_bo4500d6_support.py
GOAL: Shared test-side helpers for BO-4500d-6 and its leaves -i (finalize), -ii (fast lane) and -iii
    (quick-fix): the three JS routes that push a branch catch up through the shared step
    (templates/scripts/sync_with_main.py) and act only on the answer reader's decision.
BUSINESS CONTEXT: A route is proved by RUNNING its catch-up point under the workflow-engine harness
    against real git repositories (a local bare origin) with the real step and the real reader. The
    "replay executor" below is the test-side helper the test design names: each shell-runner dispatch
    the route makes at its catch-up point is run for real with ``sh -c`` and its real
    {command, exit_status, stdout, stderr} is fed back as that label's reply, until the route stops
    dispatching new catch-up commands. Nothing here reads a .js file for its text, except to rewrite
    the unrendered ``{{config.output_root}}`` placeholder to the absolute path of a consumer-style
    install laid out by make_layout (the template is rendered at build time, never in the source tree).
Nothing here imports the step or the reader: a missing catch-up is reported by the tests as a failed
assertion at the point of use (an assertion red), never as an import error.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

UNIT_TESTS = Path(__file__).resolve().parent.parent
REPO_ROOT = UNIT_TESTS.parent
for _p in (UNIT_TESTS, UNIT_TESTS / "scripts" / "sync_with_main", UNIT_TESTS / "workflows"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _sync_step_support as S  # noqa: E402
from _bo400e3_finalize_harness import base_responses as _finalize_base  # noqa: E402
from _quick_fix_harness import _full_success_responses as _quick_fix_base  # noqa: E402
from _workflow_engine_harness import (  # noqa: E402
    HarnessResult,
    run_workflow_under_e2,
    workspace_ensure_from_opened,
    workspace_ensure_reply,
)
from _workflow_engine_workspace import CATCH_UP_LABELS, shell_step_reply  # noqa: E402

JS_DIR = REPO_ROOT / "templates" / "workflows-js"
JS_NAMES = {"finalize": "finalize-feature.js", "fast_lane": "fast-lane-ship.js", "quick_fix": "quick-fix.js"}
ROUTES = ["finalize", "fast_lane", "quick_fix"]
HALT_STATUSES = {"halted", "blocked", "error", "failed"}
PLACEHOLDER = "{{config.output_root}}"
PROBES = ("git rev-parse --path-format=absolute --git-common-dir", "realpath -- */.git")
NEW_FILE = {"finalize": "tests/test_new_guard.py", "fast_lane": "docs/new.md", "quick_fix": "scripts/new_check.py"}
GIT_SUBS = {"fetch", "merge", "merge-base", "commit"}


# ---- the worlds ---------------------------------------------------------------------------------

def ab_world(tmp, route: str) -> S.World:
    """Branch cut at A, origin main moved to B (adds the route's new file), workspace origin/main still A,
    and the route's own work already committed on the branch (the test plays the commit agents)."""
    branch = {"finalize": "feature/x", "fast_lane": "fastlane/x", "quick_fix": "fix/x"}[route]
    w = S.World(tmp, branch=branch)
    w.m1 = w.seed({NEW_FILE[route]: "new content from B\n"}, "B")
    w.f1 = w.commit({"src/own.py": "own\n"}, "lane work")
    return w


def install_for(tmp) -> Path:
    """A consumer-style install (scripts/ and config/ beside each other); returns the step's path."""
    return S.make_layout(Path(tmp) / "install")


def stand_in_step(step: Path, text: str) -> None:
    """Replace the install's step by a script printing ``text`` (the reader still reads the real file)."""
    step.write_text("import sys\nsys.stdout.write(%r)\n" % text, encoding="utf-8")


def pid_wrapper(tmp) -> S.Wrapper:
    """The git recording wrapper that also logs, per call, the command lines of its process ancestry."""
    w = S.Wrapper(Path(tmp))
    script = (w.dir / "git").read_text()
    marker = "def sub(args):"
    probe = (
        "def _anc():\n"
        "    chain, pid = [], os.getppid()\n"
        "    for _ in range(10):\n"
        "        try:\n"
        "            chain.append(open('/proc/%d/cmdline' % pid, 'rb').read().replace(b'\\0', b' ').decode('utf-8', 'replace'))\n"
        "            pid = int(open('/proc/%d/stat' % pid).read().split(')')[1].split()[1])\n"
        "        except (OSError, ValueError, IndexError):\n"
        "            break\n"
        "        if pid <= 1:\n"
        "            break\n"
        "    return chain\n"
        f"with open({str(w.dir / 'anc.log')!r}, 'a') as _fh:\n"
        "    _fh.write(json.dumps({'argv': argv, 'ppid': os.getppid(), 'anc': _anc()}) + '\\n')\n"
    )
    (w.dir / "git").write_text(script.replace(marker, probe + marker, 1))
    return w


def ancestry_log(w: S.Wrapper) -> list[dict]:
    path = w.dir / "anc.log"
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.is_file() else []


# ---- route setup --------------------------------------------------------------------------------

def _patched_js(route: str, tmp, install_step: Path) -> Path:
    src = (JS_DIR / JS_NAMES[route]).read_text(encoding="utf-8")
    dst_dir = Path(tmp) / "patched-js"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / JS_NAMES[route]
    dst.write_text(src.replace(PLACEHOLDER, str(install_step.parent.parent)), encoding="utf-8")
    return dst


def _fast_lane_labels(world: S.World) -> dict:
    from workflows.test_bo2400f_review_and_delivery_guarantee import _GREEN_LABELS  # noqa: PLC0415

    labels = dict(_GREEN_LABELS)
    labels["workspace-ensure"] = workspace_ensure_from_opened({
        "worktree_path": str(world.ws), "branch": world.branch,
        "ac_store_path": str(world.ws / "docs" / "acceptance-criteria"), "created": True,
    })
    labels["fastlane-review"] = {"verdict_obtained": True, "high_findings": [], "medium_findings": [],
                                 "low_suppressed_count": 0, "message": "clean"}
    return labels


def base_labels(route: str, world: S.World) -> dict:
    """The route's ordinary scripted replies WITHOUT the catch-up ones: the replay runs those for real."""
    if route == "finalize":
        labels = _finalize_base(world.branch, str(world.ws))
    elif route == "quick_fix":
        labels = _quick_fix_base(**{"workspace-ensure": workspace_ensure_reply(str(world.ws), branch=world.branch)})
    else:
        labels = _fast_lane_labels(world)
    for label in CATCH_UP_LABELS:
        labels.pop(label, None)
    return labels


def route_args(route: str) -> dict:
    return {"ac": "BO-STUB-1"} if route == "fast_lane" else {}


# ---- the replay executor ------------------------------------------------------------------------

def command_of(prompt) -> str | None:
    """The one command line a shellStepDispatch prompt asks the shell-runner to run."""
    text = prompt if isinstance(prompt, str) else json.dumps(prompt)
    m = re.search(r"do not add words\.\n\n(.*?)\n\nReply with", text, re.S)
    return m.group(1).strip() if m else None


def kind_of(command: str) -> str | None:
    if "sync_with_main_answer.py" in command:
        return "reader"
    if "sync_with_main.py" in command:
        return "step"
    if command.startswith(PROBES):
        return "probe"
    return None


@dataclass
class Replay:
    route: str
    world: S.World
    result: HarnessResult
    ran: list = field(default_factory=list)       # {label, command, kind, reply, reply_text, exit_status}
    after_step: dict | None = None                # World.snapshot() right after the step command returned
    before: dict | None = None                    # World.snapshot() before the route ran
    wrapper: S.Wrapper | None = None

    def of(self, kind: str) -> list:
        return [r for r in self.ran if r["kind"] == kind]

    @property
    def step(self):
        steps = self.of("step")
        return steps[0] if steps else None

    @property
    def reader(self):
        readers = self.of("reader")
        return readers[0] if readers else None

    def call_index(self, label: str) -> int | None:
        for c in self.result.agent_calls:
            if c.label == label:
                return c.call_index
        return None

    def calls_with(self, label: str) -> list:
        return [c for c in self.result.agent_calls if c.label == label]

    def next_step_calls(self) -> list:
        """The dispatches the route makes only AFTER a successful catch-up."""
        if self.route == "finalize":
            return [c for c in self.result.agent_calls
                    if (c.phase_name or "").startswith(("Step 3", "Step 4"))
                    and c.label not in ("cleanup-baseline-worktree",)]
        label = {"fast_lane": "fastlane-pr", "quick_fix": "push-and-pr"}[self.route]
        return self.calls_with(label)

    def stopped(self) -> bool:
        res = self.result.result
        return isinstance(res, dict) and res.get("status") in HALT_STATUSES

    def halt_text(self) -> str:
        return json.dumps(self.result.result, default=str)

    def step_answer(self) -> dict:
        """The answer the REAL step printed (the reply file's bytes), parsed."""
        assert self.step is not None, "the route never dispatched the catch-up step"
        return json.loads(self.step["reply_text"])

    def reader_decision(self) -> dict:
        """The reader's own decision for the same bytes, obtained by running the real reader on stdin."""
        assert self.step is not None, "the route never dispatched the catch-up step"
        return S.decision(self.step["reply_text"])


def _execute(command: str, world: S.World, wrapper: S.Wrapper | None) -> dict:
    env = S.base_env(wrapper.env() if wrapper else None)
    proc = subprocess.run(["sh", "-c", command], cwd=str(world.ws), env=env, capture_output=True,
                          text=True, check=False, timeout=180)
    return shell_step_reply(proc.stdout, proc.returncode, proc.stderr, command=command)


def _reply_text(command: str, reply: dict, route_ws: Path) -> str:
    """What the step printed: its reply file when the command redirects to one, else the relayed stdout."""
    m = re.search(r">\s*\"((?:[^\"\\]|\\.)*)\"", command) or re.search(r">\s*(\S+)", command)
    if m and Path(m.group(1)).is_file():
        return Path(m.group(1)).read_bytes().decode("utf-8", "replace")
    return reply.get("stdout", "")


def replay(route: str, world: S.World, install_step: Path, tmp, *, extra: dict | None = None,
           overrides: dict | None = None, wrapper: S.Wrapper | None = None, args: dict | None = None,
           max_passes: int = 14) -> Replay:
    """Run ``route`` to its end, executing every catch-up dispatch (and the maker's location probes) for
    real. ``overrides`` maps a kind ("step" | "reader") to a raw reply used INSTEAD of running it."""
    js = _patched_js(route, tmp, install_step)
    labels = {**base_labels(route, world), **(extra or {})}
    done: dict = {}
    rp = Replay(route=route, world=world, result=HarnessResult(), wrapper=wrapper, before=world.snapshot())
    for _ in range(max_passes):
        rp.result = run_workflow_under_e2(js, timeout=120, label_responses={**labels, **done},
                                          args={**route_args(route), **(args or {})})
        assert rp.result.error == "", f"harness error: {rp.result.error}"
        fresh = None
        for call in rp.result.agent_calls:
            if not call.unscripted or call.label in done:
                continue
            command = command_of(call.prompt)
            kind = kind_of(command) if command else None
            if kind is not None:
                fresh = (call, command, kind)
                break
        if fresh is None:
            return rp
        call, command, kind = fresh
        if overrides and kind in overrides:
            reply = overrides[kind]
        else:
            reply = _execute(command, world, wrapper)
        done[call.label] = reply
        text = _reply_text(command, reply, world.ws) if isinstance(reply, dict) else ""
        rp.ran.append({"label": call.label, "command": command, "kind": kind, "reply": reply,
                       "reply_text": text, "call_index": call.call_index})
        if kind == "step":
            rp.after_step = world.snapshot()
    return rp


def assert_step_ran(rp: Replay) -> None:
    assert rp.step is not None, (
        f"{rp.route}: the route never dispatched the shared catch-up step (no shell-runner command "
        f"naming sync_with_main.py); dispatched labels: {[c.label for c in rp.result.agent_calls]}")
    assert rp.reader is not None, f"{rp.route}: the route never dispatched the answer reader"


# ---- reply worlds shared by the route-common and leaf tests ---------------------------------------

REPLY_KINDS = ["dirty_tree", "deletions_found", "conflict_unmerged_paths", "conflict_markers_remain",
               "hook_failed", "empty", "not_json", "already_up_to_date", "prose_step_decline"]
HALTING_REAL = ["dirty_tree", "deletions_found", "conflict_unmerged_paths", "conflict_markers_remain", "hook_failed"]
STAND_IN_TEXT = {"empty": "", "not_json": "merge done\n", "already_up_to_date": json.dumps({"status": "already_up_to_date"}) + "\n"}
PROSE_DECLINE = "I am sorry, I cannot run that command as given."


def reply_world(kind: str, route: str, tmp) -> S.World:
    """A real repository in which the step gives ``kind`` of reply (stand-in kinds use the A/B world)."""
    if kind == "dirty_tree":
        w = ab_world(tmp, route)
        w.write({"README.md": "locally changed, tracked, uncommitted\n"})
        return w
    if kind == "deletions_found":
        return S.sc_lossy(tmp)
    if kind == "conflict_unmerged_paths":
        return S.sc_conflict(tmp)
    if kind == "conflict_markers_remain":
        return S.sc_markers(tmp)[0]
    if kind == "hook_failed":
        return S.sc_hook_failed(tmp)
    return ab_world(tmp, route)


def run_kind(kind: str, route: str, tmp, *, wrapper: S.Wrapper | None = None) -> Replay:
    """Run ``route`` to its end in the world of ``kind`` (stand-in step, or a prose decline, when the kind says so)."""
    w = reply_world(kind, route, tmp)
    step = install_for(tmp)
    overrides = None
    if kind in STAND_IN_TEXT:
        stand_in_step(step, STAND_IN_TEXT[kind])
    if kind == "prose_step_decline":
        overrides = {"step": PROSE_DECLINE}
    return replay(route, w, step, tmp, overrides=overrides, wrapper=wrapper)


def reply_target(command: str) -> str | None:
    m = re.search(r">\s*\"((?:[^\"\\]|\\.)*)\"", command)
    return m.group(1) if m else None
