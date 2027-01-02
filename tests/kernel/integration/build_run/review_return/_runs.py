"""Build runs whose review has serious findings, shared by the DK-900b-1-xviii tests.

The reviewer's verdicts are set per review; the last one stays. At each review the change is read
as the real reviewer reads it: the diff of the workspace against the merge base with origin/main.
"""

# criterion: DK-900b-1-xviii
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    CODE,
    GOOD,
    _drafts,
)

SOURCE, TEST = _answers.SOURCE_PATH, _answers.TEST_PATH
GATE = "gate_review"
#: Longer than any cut of the run, with quotes and a second line: only a whole copy holds its end.
TAIL = f"\n  \"badge\" never says 'sold out' -> {'x' * 4000} END-OF-FINDING"
ON_CODE = f"{SOURCE}:3 the new branch is never reached by the shop.{TAIL} (code)"
ON_TESTS = f"{TEST}:16 the test only calls a pure function.{TAIL} (tests)"
NO_FILE = f"the whole change forgets the plant shop's basket.{TAIL} (no file)"
MEDIUM = "scripts/x.py:3 the name could be clearer"
CLEAN: dict[str, Any] = {}


def high(*findings: str, medium: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"high_findings": list(findings), "medium_findings": list(medium)}


def code(mark: str, text: str = CODE) -> dict[str, str]:
    """A right draft of the coder that can be told from the others."""
    return {SOURCE: f"{text}# {mark}\n"}


def tests(mark: str, text: str = GOOD) -> str:
    return f"{text}\n\n# {mark}\n"


@dataclass
class Seen:
    """One driven run and what happened in it."""

    project: sup.Project
    verdicts: list[dict[str, Any]]
    tests: list[str]
    codes: list[dict[str, str]]
    unnoticed: int = 0
    outcome: Any = None
    #: Every specialist call over all drives: its role and what it was told.
    roles: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    #: The change each review saw.
    diffs: list[str] = field(default_factory=list)

    def told(self, role: str) -> list[str]:
        return [goal for name, goal in zip(self.roles, self.goals, strict=True) if name == role]

    def question(self) -> str:
        packet = self.project.store().load_interaction(
            sup.RUN_ID, self.outcome.gate.interaction_id)
        return packet.question

    def steps(self, *names: str) -> list[str]:
        return [name for name in self.project.nodes() if not names or name in names]

    def text(self, path: str) -> str:
        return (self.project.workspace / path).read_text(encoding="utf-8")


def change_under_review(workspace: Any) -> str:
    """The diff the real reviewer is sent."""
    from kernel.standalone_agent.families.review import change

    start = change.merge_base(workspace, "origin/main")
    paths = change.changed_paths(workspace, start)
    return "".join(item.text for item in change.file_diffs(workspace, start, paths).values())


def _watch(seen: Seen, patch: pytest.MonkeyPatch) -> None:
    from kernel.standalone_agent import graph_node

    real = graph_node.run_assignment

    def assigned(assignment, **parameters):
        role = assignment["role"]
        if role == "pr-reviewer":
            seen.diffs.append(change_under_review(seen.project.workspace))
        invocation, result = real(assignment, **parameters)
        seen.roles.append(role)
        seen.goals.append(assignment["goal"])
        payload = json.loads(json.dumps(result.output_payload))
        if role == "pr-reviewer":
            payload.update(seen.verdicts[min(len(seen.diffs), len(seen.verdicts)) - 1])
        elif role == "test-breaker" and seen.roles.count(role) <= seen.unnoticed:
            for entry in payload["entries"]:
                if entry["name"] == _answers.STOCKED:
                    planted = entry["replacements"][0]
                    planted["new"] = planted["old"].replace("out-of-stock", "gone")
        return invocation, result.model_copy(update={"output_payload": payload})

    patch.setattr(graph_node, "run_assignment", assigned)


def drive(seen: Seen, action: Any) -> Any:
    """Run ``action`` with the run's stand-ins in place; drafts go on where they stopped."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(seen.project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(seen.project.log_root)}))
        sup.scenario(seen.project, patch)
        writers, coders = seen.roles.count("test-writer"), seen.roles.count("python-coder")
        _drafts(patch, seen.tests[writers:] or seen.tests[-1:],
                seen.codes[coders:] or seen.codes[-1:])
        _watch(seen, patch)
        seen.outcome = action()
    return seen.outcome


def made(install: Any, base: Any, verdicts: list[dict[str, Any]], **answers: Any) -> Seen:
    """A run that is set up and not started; by default every draft is right and told apart."""
    return Seen(sup.make_project(install, base), verdicts, **{
        "tests": [tests(f"tests {n}") for n in range(1, 7)],
        "codes": [code(f"code {n}") for n in range(1, 7)], **answers})


def run(install: Any, base: Any, verdicts: list[dict[str, Any]], **answers: Any) -> Seen:
    seen = made(install, base, verdicts, **answers)
    drive(seen, lambda: sup.start(seen.project))
    return seen


def answer(seen: Seen, action: str) -> Any:
    return drive(seen, lambda: sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": seen.outcome.gate.gate_id, "action": action},
        install_root=seen.project.install))


def go_on(seen: Seen) -> Any:
    return drive(seen, lambda: sup.graph().continue_build_run(
        sup.RUN_ID, install_root=seen.project.install))
