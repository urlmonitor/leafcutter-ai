"""The fixtures of the relay tests: the answer tests' project and the real waiting runs."""

from __future__ import annotations

from tests.kernel.integration.build_run.merge_question.conftest import started
from tests.kernel.integration.planning_run._support import install
from tests.kernel.integration.planning_run.answer.conftest import waiting
from tests.kernel.integration.run_answer.conftest import project

__all__ = ["install", "project", "started", "waiting"]
