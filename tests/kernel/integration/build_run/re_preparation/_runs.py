"""Build runs in which planted mistakes go unnoticed, shared by the DK-900b-1-xvi tests.

The preparer's replies are set per reply: for each name the word that replaces "out-of-stock" in
the sold-out branch (``gone``), a whole list of replacements, or nothing for the recorded
alteration, which the tests notice. As the real admission enforces, a reply answers only the
names it was asked for. Every call of the reset command and every specialist call is recorded in one list, in order.
"""

# criterion: DK-900b-1-xvi
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import logging
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    GOOD,
    _drafts,
)

SOLD_OUT, STOCKED = _answers.SOLD_OUT, _answers.STOCKED
#: A sold-out test that misses a sold-out alteration answering any word but "in-stock".
WEAK = GOOD.replace('assert badge(0) == "out-of-stock"', 'assert badge(0) != "in-stock"')
OLD = '"in-stock" if stock > 0 else "out-of-stock"'
WRONG_GATE = "gate_wrong_version_check"
BY_RUN = "re-prepared: pin reset by the build run"
REFUSE = "could_not_prepare"


def altered(word: str) -> str:
    """The alteration that answers ``word`` for a sold-out plant; longer than the answer cut."""
    return f'"in-stock" if stock > 0 else "{word}"  # {word}-{"x" * 1700}'


def first(word: str) -> list[dict[str, str]]:
    return [{"path": _answers.SOURCE_PATH, "old": OLD, "new": altered(word)}]


@dataclass
class Seen:
    """One driven run and what happened in it."""

    project: sup.Project
    outcome: Any = None
    events: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    replies: list[dict[str, Any]] = field(default_factory=list)
    #: The coder's drafts in order; None: the one recorded draft.
    codes: list[dict[str, str]] | None = None
    fail_reset: bool = False
    made: int = 0
    #: What the first drive left, for tests that read it after the run went on.
    extra: dict[str, Any] = field(default_factory=dict)

    def resets(self) -> list[list[str]]:
        return [event["args"] for event in self.events if event["event"] == "reset"]

    def reset_names(self) -> list[str]:
        return [args[args.index("--name") + 1] for args in self.resets()]

    def calls(self, role: str) -> list[dict[str, Any]]:
        return [event for event in self.events if event["event"] == role]

    def roles(self) -> list[str]:
        return [event["event"] for event in self.events]

    def pins(self) -> dict[str, Any]:
        path = self.project.workspace / ".git" / "leafcutter" / "pins" / f"{_answers.AC_ID}.json"
        return json.loads(path.read_text(encoding="utf-8"))["pins"]

    def question(self) -> str:
        packet = self.project.store().load_interaction(
            sup.RUN_ID, self.outcome.gate.interaction_id)
        return packet.question


def _watch(seen: Seen, patch: pytest.MonkeyPatch) -> None:
    """Record the reset calls and specialist calls, and set the preparer's replies."""
    from kernel.graphs.build_run import scripts
    from kernel.standalone_agent import graph_node

    call, assign = scripts.call, graph_node.run_assignment

    def called(env, node, script, arguments, **more):
        if script == scripts.WV_WRITER and arguments[0] == "reset":
            if seen.fail_reset:
                seen.events.append({"event": "failed reset", "args": list(arguments)})
                arguments = ["reset", "--work-key", "not/one/segment", *arguments[3:]]
            else:
                seen.events.append({"event": "reset", "args": list(arguments)})
        return call(env, node, script, arguments, **more)

    def assigned(assignment, **parameters):
        invocation, result = assign(assignment, **parameters)
        role = assignment["role"]
        seen.events.append({"event": role, "assignment": json.loads(json.dumps(assignment))})
        if role != "test-breaker":
            return invocation, result
        wanted = seen.replies[min(seen.made, len(seen.replies) - 1)]
        seen.made += 1
        reply = json.loads(json.dumps(result.output_payload))
        asked = {item["name"] for item in assignment["wrong_versions"]}
        reply["entries"] = [entry for entry in reply["entries"] if entry["name"] in asked]
        for entry in reply["entries"]:
            word = wanted.get(entry["name"])
            if isinstance(word, list):
                entry["replacements"] = word
            elif word == REFUSE:
                entry.update({"status": REFUSE, "reason": "no idea", "replacements": []})
            elif word is not None:
                entry["replacements"][0]["new"] = altered(word)
        return invocation, result.model_copy(update={"output_payload": reply})

    patch.setattr(scripts, "call", called)
    patch.setattr(graph_node, "run_assignment", assigned)


class _Warnings(logging.Handler):
    def __init__(self, seen: Seen) -> None:
        super().__init__(logging.WARNING)
        self.seen = seen

    def emit(self, record: logging.LogRecord) -> None:
        self.seen.warnings.append(record.getMessage())


def drive(seen: Seen, tests: list[str], action: Any) -> Any:
    """Run ``action`` with the run's stand-ins in place and return its outcome."""
    handler = _Warnings(seen)
    logger = logging.getLogger("kernel.graphs.build_run")
    logger.addHandler(handler)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            sup._put(seen.project.install / "config" / "knowledge_sink.json",
                     json.dumps({"operational_log_root": str(seen.project.log_root)}))
            sup.scenario(seen.project, patch)
            _drafts(patch, tests, seen.codes)
            _watch(seen, patch)
            seen.outcome = action()
    finally:
        logger.removeHandler(handler)
    return seen.outcome


def run(install, base, tests: list[str], replies: list[dict], *, fail_reset: bool = False,
        codes: list[dict[str, str]] | None = None, pinned: dict[str, list] | None = None,
        **workspace: Any) -> Seen:
    """Drive one run. ``pinned``: wrong versions the work holds a pin for before the run."""
    seen = Seen(sup.make_project(install, base, **workspace), replies=replies,
                fail_reset=fail_reset, codes=codes)
    if pinned:
        _store_pins(seen.project, pinned)
    drive(seen, tests, lambda: sup.start(seen.project))
    return seen


def _store_pins(project: sup.Project, pinned: dict[str, list]) -> None:
    """Pins in the store's own shape, as an earlier run of the same work leaves them."""
    pins = {}
    for name, replacements in pinned.items():
        canon = json.dumps(replacements, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        pins[name.casefold()] = {
            "name": name, "replacements": replacements, "failed_check": None, "reset": False,
            "alteration_id": "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16],
            "cleared_alteration_id": None}
    sup._put(project.workspace / ".git" / "leafcutter" / "pins" / f"{_answers.AC_ID}.json",
             json.dumps({"work_key": _answers.AC_ID, "pins": pins}))


def answer(seen: Seen, action: str, tests: list[str]) -> Any:
    return drive(seen, tests, lambda: sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": WRONG_GATE, "action": action},
        install_root=seen.project.install))


def go_on(seen: Seen, tests: list[str]) -> Any:
    return drive(seen, tests, lambda: sup.graph().continue_build_run(
        sup.RUN_ID, install_root=seen.project.install))
