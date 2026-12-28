"""
MODULE: tests.kernel.model_size_support
GOAL: The claude process double and the live-step driver of the DK-900b-2-ii / -iii tests.
BUSINESS CONTEXT: DK-900b-2-ii, -iii. No test calls a model; only find_claude and the process
    boundary of kernel.standalone_agent.ba.claude_host are replaced.
ARCHITECTURE: Not a test module. Nothing here depends on a new name of the code under test:
    sizes are set by an override settings file and read back from the run's files.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kernel.standalone_agent.ba import claude_host
from tests.kernel import run_usage_support as sup

COUNTS = {"input_tokens": 7100, "output_tokens": 7400,
          "cache_creation_input_tokens": 18300, "cache_read_input_tokens": 12400}
_PER_MODEL = {"inputTokens": 7100, "outputTokens": 7400,
              "cacheCreationInputTokens": 18300, "cacheReadInputTokens": 12400}
_AUXILIARY = {"inputTokens": 900, "outputTokens": 30,
              "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0}
MIRROR = "mirror-the-request"
OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
REASON = ("There's an issue with the selected model (sonnet). It may not exist or you may "
          "not have access to it.")


def flag(argv: list[str], name: str) -> str | None:
    """The value given to one option of the claude command; None when it is not given."""
    return argv[argv.index(name) + 1] if name in argv else None


class FakeClaude:
    """Stands in for the claude process: records argv and environment, answers as told.

    ``answering`` is the model the reply names (MIRROR: one of the asked-for family, None: the
    reply names none). ``auxiliary`` adds a second, small model, as the CLI's side call does.
    ``error`` makes the reply an is_error one with that text, ended with ``exit_code``.
    """

    def __init__(self, monkeypatch: Any, *, answering: str | None = MIRROR,
                 auxiliary: str | None = None, error: str | None = None, exit_code: int = 0,
                 during: Any = None) -> None:
        self.answering, self.auxiliary = answering, auxiliary
        self.error, self.exit_code, self.during = error, exit_code, during
        self.argvs: list[list[str]] = []
        self.environments: list[dict[str, str]] = []
        monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
        monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
            run=self.run, TimeoutExpired=subprocess.TimeoutExpired))
        for alias in ("FABLE", "OPUS", "SONNET", "HAIKU"):
            monkeypatch.delenv(f"ANTHROPIC_DEFAULT_{alias}_MODEL", raising=False)

    def run(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.argvs.append(list(argv))
        env = kwargs.get("env")
        self.environments.append(dict(os.environ if env is None else env))
        if self.during is not None:
            self.during()
        return subprocess.CompletedProcess(
            argv, self.exit_code, json.dumps(self._envelope(argv)), "")

    def _envelope(self, argv: list[str]) -> dict[str, Any]:
        if self.error is not None:
            return {"type": "result", "subtype": "success", "is_error": True, "num_turns": 1,
                    "api_error_status": 404, "result": self.error}
        reply = {
            "output": {sup.build.PAYLOAD_KEY[sup.build.CODER]: [sup.build.TARGET],
                       sup.build.EVIDENCE_KEY[sup.build.CODER]: dict(sup.build.UNOBSERVED),
                       "consumed_tests": [sup.build.SUPPLIED]},
            "contents": {sup.build.TARGET:
                         f"# {sup.build.AC_ID}\ndef availability(stock):\n    return 'x'\n"},
        }
        envelope = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
                    "result": json.dumps(reply), "usage": dict(COUNTS)}
        asked = flag(argv, "--model")
        answering = self.answering
        if answering == MIRROR:
            answering = f"claude-{asked}-5-5" if asked else OPUS
        if answering is not None:
            models = {answering: dict(_PER_MODEL)}
            if self.auxiliary:
                models[self.auxiliary] = dict(_AUXILIARY)
            envelope["modelUsage"] = models
        return envelope


def settings_file(folder: Path, sizes: dict[str, str], *, provider: str = "claude",
                  models: dict[str, Any] | None = None, name: str = "sizes") -> Path:
    """An override file: every step on ``provider``, with the size given per step id."""
    data: dict[str, Any] = {
        "default": {"provider": provider, "allowance_tokens": 10_000_000},
        "steps": {step: {"model_tier": size} for step, size in sizes.items()}}
    if models is not None:
        data["models"] = models
    path = folder / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def live_step(folder: Path, install_root: Path, store: Any, step_id: str,
              override: Path) -> Any:
    """Run one step of gr-build-0301 through the runtime, its settings read from configuration.

    The role is the coder for every step id: the size belongs to the step, not to the role.
    """
    from kernel.graphs import runtime
    from kernel.graphs.model_step import load_step_settings

    workspace = sup.build.build_workspace(folder / step_id, sup.build.CODER)
    fields = sup.build.assignment(sup.build.CODER)
    goal = fields.pop("goal")
    fields["limits"] = {**fields["limits"], "tokens": 400_000}
    return runtime.run_model_step_once(
        runtime.ModelStep(step_id, ("request",), fields), {"request": goal},
        settings=load_step_settings(step_id, override), run_store=store, run_id=sup.BUILD,
        workspace=workspace, install_root=install_root, output_dir=workspace / "results")


def requested(tier: str, model: str, effort: str = "medium") -> dict[str, str]:
    """The record of what was asked for, as it lies in the run's files."""
    return {"tier": tier, "model": model, "effort": effort}


def served(step: Any) -> dict[str, Any]:
    """The serving record of a stored step run, as stored.

    A contract's schema_version inside "requested" is not part of what was asked for.
    """
    found = step.model_dump(mode="json")["served"]
    found.get("requested", {}).pop("schema_version", None)
    return found


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [test-writer]: Support of the red-first model-size tests. (#DK-900b-2-ii)
# ====================================================================
