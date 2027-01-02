"""Build runs whose reviewer goes through its real admission and checks (DK-900b-1-xix).

Only the offline stand-in of the reviewer is replaced: it is handed the evidence a model would be
sent and answers every line of the list, as the test says.
"""

# criterion: DK-900b-1-xix
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
import yaml

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.review_return import _runs as rv

OTHER = "scripts/shop_window.py"
TEST_NAME = f"{rv.TEST}::{_answers.TEST_NAMES[0]}"
OUTCOMES = ("it shows out-of-stock and a stocked plant shows in-stock,",
            "the word is one the shop knows, whatever the stock was before.")
TECHNICAL = ("The badge is computed in one place only.",
             "No other module decides about stock; the shop window asks for the badge.")
RECORD: dict[str, Any] = {
    "criteria": ("Given a plant with no stock,\nWhen the badge is read,\n"
                 f"Then {OUTCOMES[0]}\nAnd the word is one the shop knows,\n"
                 "  whatever the stock was before.\n"),
    "it_requirements": list(TECHNICAL),
    "declared_files": [{"path": rv.SOURCE, "state": "existing"},
                       {"path": OTHER, "state": "existing"}],
}
Change = Callable[[dict[str, dict[str, Any]]], Any]


def met(line: dict[str, str]) -> dict[str, Any]:
    """The answer of a careful reviewer to a line that is met."""
    kind = line["id"][0]
    return {"id": line["id"], "met": True, "where": "" if kind == "F" else f"{rv.SOURCE}:3",
            "test": TEST_NAME if kind == "C" else "",
            "why": "nothing in it depends on the badge" if kind == "F" else ""}


def nothing(answers: dict[str, dict[str, Any]]) -> None:
    """Every line is met."""


def unmet(name: str, why: str, where: str = "") -> Change:
    """This one line is not met."""
    def change(answers: dict[str, dict[str, Any]]) -> None:
        answers[name].update(met=False, why=why, where=where, test="")

    return change


def made(install: Any, base: Any, **record: Any) -> rv.Seen:
    """A run with two criteria, two technical requirements and a declared file nobody changes."""
    seen = rv.made(install, base, [rv.CLEAN])
    root = seen.project.workspace
    path = root / _answers.RECORD_PATH
    stored = {**_answers.RECORD, **RECORD, **record}
    sup._put(path, yaml.safe_dump(stored, sort_keys=False))
    sup._put(root / OTHER, "WINDOW = 1\n")
    sup.git(root, "add", "-A")
    sup.git(root, "commit", "-q", "-m", "two lines each")
    sup.git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return seen


def commit_file(project: Any, path: str, text: str) -> None:
    """A file the base already holds."""
    root = project.workspace
    sup._put(root / path, text)
    sup.git(root, "add", "-A")
    sup.git(root, "commit", "-q", "-m", path)
    sup.git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


class Reviewer:
    """Answers the n-th call as the n-th change says; the last one stays."""

    def __init__(self, *changes: Change, medium: tuple[str, ...] = ()) -> None:
        self.changes, self.medium = changes, medium
        #: What each call was asked: line id -> text.
        self.asked: list[dict[str, str]] = []

    def __call__(self, case: Any) -> dict[str, Any]:
        lines = case.evidence.get("checklist_lines", [])
        self.asked.append({line["id"]: line["line"] for line in lines})
        answers = {line["id"]: met(line) for line in lines}
        # Not asked about any line, it answers none, as a model would.
        changed = NO_LIST if not lines else self.changes[min(len(self.asked), len(self.changes)) - 1](answers)
        answer = {"verdict_obtained": True, "high_findings": [], "medium_findings": [*self.medium],
                  "low_suppressed_count": 0, "message": "judged", "anomalies": [],
                  "checklist": list(answers.values()) if changed is None else changed}
        return {key: value for key, value in answer.items() if value is not NO_LIST}


#: A change that answers this leaves the list out of the answer.
NO_LIST = object()


def drive(seen: rv.Seen, reviewer: Reviewer, action: Callable[[], Any]) -> Any:
    from kernel.standalone_agent.families.planning.family import STAGES

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_answers, "NOT_STANDALONE", ("test-breaker",))
        patch.setitem(STAGES, "review", STAGES["review"]._replace(stand_in=reviewer))
        return rv.drive(seen, action)


def run(seen: rv.Seen, reviewer: Reviewer) -> Any:
    return drive(seen, reviewer, lambda: sup.start(seen.project))


def go_on(seen: rv.Seen, reviewer: Reviewer) -> Any:
    return drive(seen, reviewer, lambda: sup.graph().continue_build_run(
        sup.RUN_ID, install_root=seen.project.install))


def told(seen: rv.Seen, role: str) -> list[str]:
    """What each call of this role was told, refused ones included."""
    return [call["goal"] for call in seen.project.calls if call["role"] == role]


def roles(seen: rv.Seen) -> list[str]:
    return [call["role"] for call in seen.project.calls]


def pull_request(seen: rv.Seen) -> str:
    return (seen.project.log_root / "runs" / sup.RUN_ID / "work" / "pr-body.md").read_text(
        encoding="utf-8")
