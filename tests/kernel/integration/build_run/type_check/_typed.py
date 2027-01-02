"""Build runs in a project whose pull requests pass the real type check (DK-900b-1-xx).

The project holds this repository's own ci.yml and the two scripts its type check consists of.
"""

# criterion: DK-900b-1-xx
from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    CODE,
    GOOD,
    GREEN_GATE,
    _drafts,
)

REPO = Path(__file__).resolve().parents[5]
CHECK = (".github/workflows/ci.yml", "scripts/run_ci_local.py", "scripts/ci/mypy_ratchet.py")
SOURCE, TEST = _answers.SOURCE_PATH, _answers.TEST_PATH
FOUR = ["test-writer", "python-coder", "pr-reviewer", "test-breaker"]
WHAT = ('new error [assignment] Incompatible types in assignment (expression has type "str", '
        'variable has type "int")')
#: Each holds one type error and is right otherwise.
TYPED_CODE = f'{CODE}\n\nLIMIT: int = "three"\n'
TYPED_TEST = f'{GOOD}\n\nROUNDS: int = "three"\n'
NAMES = {"code": "LIMIT", "tests": "ROUNDS"}


def finding(path: str, text: str) -> str:
    """The finding on the type error of a draft, as GitHub words it."""
    line = next(number for number, row in enumerate(text.splitlines(), 1)
                if row.endswith(': int = "three"'))
    return f"{path}:{line}: {WHAT}"


CODE_FINDING, TEST_FINDING = finding(SOURCE, TYPED_CODE), finding(TEST, TYPED_TEST)


def sent(text: str) -> str:
    """This text as it stands in a request, whose values are JSON."""
    return json.dumps(text)[1:-1]


def made(install: Path, base: Path, files: dict[str, str] | None = None, *,
         check: bool = True) -> sup.Project:
    """A project with the type check and these further committed files."""
    project = sup.make_project(install, base)
    texts = {name: (REPO / name).read_text(encoding="utf-8") for name in CHECK} if check else {}
    for name, text in {**texts, **(files or {})}.items():
        sup._put(project.workspace / name, text)
    sup.git(project.workspace, "add", "-A")
    sup.git(project.workspace, "commit", "-q", "--allow-empty", "-m", "the type check")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    return project


def drive(project: sup.Project, tests: list[str], codes: list[str],
          action: Callable[[], Any]) -> Any:
    """One drive whose authors answer these drafts in turn; the last one stays."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        sup._put(project.install / "config" / "knowledge_sink.json",
                 json.dumps({"operational_log_root": str(project.log_root)}))
        sup.scenario(project, patch)
        _drafts(patch, tests, [{SOURCE: text} for text in codes])
        return action()


def run(project: sup.Project, tests: list[str] | None = None,
        codes: list[str] | None = None) -> Any:
    return drive(project, tests or [GOOD], codes or [CODE], lambda: sup.start(project))


def choose(project: sup.Project, action: str, tests: list[str], codes: list[str]) -> Any:
    """A person's choice at the question of the green gate."""
    return drive(project, tests, codes, lambda: sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": GREEN_GATE, "action": action}, install_root=project.install))


def roles(project: sup.Project) -> list[str]:
    return [call["role"] for call in project.calls]


def told(project: sup.Project, role: str) -> list[str]:
    return [call["goal"] for call in project.calls if call["role"] == role]


def question(project: sup.Project, outcome: Any) -> str:
    packet: Any = project.store().load_interaction(sup.RUN_ID, outcome.gate.interaction_id)
    return str(packet.question)


def greens(project: sup.Project) -> list[dict[str, Any]]:
    """What each green gate recorded."""
    return [step.output for step in project.steps() if step.node_id == "green_gate"]


def pull_request(project: sup.Project) -> str:
    return (project.log_root / "runs" / sup.RUN_ID / "work" / "pr-body.md").read_text(
        encoding="utf-8")
