"""BO-2400a-4-vi: the question after a second failed green check names why the first test failed."""

from __future__ import annotations

from typing import Any, cast

import pytest

from kernel.graphs.build_run import gate_steps

REASON = "Add it to GRAPH_RUN_FILES"
NAMES = [f"unit_tests/test_a_rather_long_name_of_a_test_file.py::test_number_{n}"
         for n in range(40)]


def _question(monkeypatch: pytest.MonkeyPatch, answer: dict) -> str:
    """The question the run would wait at for this answer of the green check."""
    asked: dict[str, Any] = {}
    monkeypatch.setattr(gate_steps, "_ask", lambda env, state, **kwargs: asked.update(kwargs) or {})
    state: Any = {"gate_stage": "green_gate", "ac_id": "UXP-920a-1", "green_runs": 2,
                  "code_gate_answer": answer}
    gate_steps.open_code_gate(cast(Any, None), state)
    return asked["question"]


def test_the_reason_of_the_first_failing_test_stands_in_the_question(monkeypatch):
    # covers: BO-2400a-4-vi
    # angle: criterion
    errors = [{"nodeid": NAMES[0], "error": "AssertionError: " + "x" * 500 + REASON},
              {"nodeid": NAMES[1], "error": "AssertionError: another"}]
    question = _question(monkeypatch, {"green": False, "coverage_ok": True,
                                       "failing_tests": NAMES, "errors": errors})

    assert question.startswith("The green_gate failed again for UXP-920a-1: ")
    assert NAMES[0] in question
    assert f"{REASON}\nGate answer: {{" in question
    assert question.endswith("Retry the gate, redraft the code or cancel?")


def test_an_answer_without_error_texts_is_asked_about_as_before(monkeypatch):
    # covers: BO-2400a-4-vi
    # angle: boundary
    question = _question(monkeypatch, {"green": False, "failing_tests": NAMES[:1]})

    assert question == (
        "The green_gate failed again for UXP-920a-1: the tests are not green. "
        f'{{"green": false, "failing_tests": ["{NAMES[0]}"]}} '
        "Retry the gate, redraft the code or cancel?")
