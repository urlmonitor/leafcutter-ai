"""
MODULE: tests.kernel.integration.run_relay._support
GOAL: The relay command as an agent session calls it.
BUSINESS CONTEXT: DK-900f-1-v (ADR-085 Amendment 3).
ARCHITECTURE: Not a test module. Built on run_answer/_support.py. The interface:

leafcutter relay <run-id> <interaction-id> <state-revision>
    stdin: {"answer": {...}, "words": str, "said_at": ISO 8601 with an offset}
    stdout: what `submit` gives, plus relay: {passed_on_by, words, said_at}
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any

from kernel.contracts import Choice, HumanQuestion
from kernel.contracts.base import new_id
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.integration.run_start._support import Answered

#: Quotes, umlauts, a line break and spaces at both ends: all of it must survive.
WORDS = '  Ja, "offline stub test", so machen \u2013 für beide Fälle.\nDanke \U0001f44d  '
SAID = "2026-03-02T09:15:00+01:00"
SAID_UTC = "2026-03-02T08:15:00+00:00"
NOW = "2026-03-02T08:20:00Z"
LEFT_OUT = object()


def body(answer: Any = None, words: Any = WORDS, said_at: Any = SAID, **more: Any) -> str:
    """Return the request; a part given as LEFT_OUT is missing in it."""
    parts = {"answer": sup.PLAIN if answer is None else answer, "words": words,
             "said_at": said_at, **more}
    return json.dumps({key: value for key, value in parts.items() if value is not LEFT_OUT})


def relay(project: sup.Project, answer: Any = None, *, run_id: str = sup.RUN,
          interaction_id: str = sup.QID, revision: int = 0, marker: str | None = "CLAUDECODE",
          raw: str | bytes | None = None, more_args: tuple[str, ...] = (),
          at: str = NOW, **parts: Any) -> Answered:
    """Pass an answer on from an agent session (marker None: from a plain shell)."""
    with project.monkeypatch.context() as patch:
        if marker:
            patch.setenv(marker, "1")
        return project.call(
            "relay", run_id, interaction_id, str(revision), *more_args,
            stdin=body(answer, **parts) if raw is None else raw, at=at)


def ask(project: sup.Project, interaction_id: str, asked_at: datetime,
        *choices: str) -> None:
    """Let the run ask one more question, at a time of the test's choice."""
    project.store().save_interaction(sup.RUN, HumanQuestion(
        id=interaction_id, work_item_id=new_id("work"), question="And this one?",
        choices=[Choice(id=c, label=c, consequences="made up") for c in choices],
        free_text_allowed=not choices, state_revision=0, created_at=asked_at))


def shown(project: sup.Project, run_id: str = sup.RUN) -> dict[str, list[dict[str, Any]] | None]:
    """Return relayed_answers as the list, the status and the result show it."""
    (listed,) = [run for run in project.call("list").ok()["runs"] if run["run_id"] == run_id]
    return {"list": listed.get("relayed_answers"),
            "status": project.call("status", run_id).ok().get("relayed_answers"),
            "result": project.call("result", run_id).ok().get("relayed_answers")}
