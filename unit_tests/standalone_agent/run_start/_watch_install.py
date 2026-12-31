"""A private copy of the deployed install with a build run started by its own run command.

Shared by the DK-900e-1-iii and DK-900e-1-iv install tests. The three outward steps are the
stand-ins of the build-run tests, GitHub is the shared stand-in and the models are ``scripted``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.pr_watch import _support as watch
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

DRIVER = Path(__file__).resolve().parent / "_watch_driver.py"
ANSWERS = Path(_answers.__file__).resolve()
_SCRIPTED = {"default": {"allowance_tokens": 120000, "provider": "scripted",
                         "model_tier": "tier-under-test"},
             "provider_overhead_tokens": {"scripted": 0}}


class Installed:
    """One private install, its project and its GitHub."""

    def __init__(self, deployed: Path, base: Path, patch: Any) -> None:
        patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
        shutil.copytree(deployed.parent, base / "consumer")
        self.install = base / "consumer" / ".leafcutter"
        for name in build.STAND_INS:
            shutil.copyfile(Path(build.__file__).parent / "_stand_ins.py",
                            self.install / "scripts" / name)
        (self.install / "kernel" / "graphs" / "model_steps.json").write_text(
            json.dumps(_SCRIPTED), encoding="utf-8")
        self.project = build.make_project(self.install, base)
        self.github = gh.install(patch, self.project.workspace.parent)
        self.run_id = ""

    def show(self, done: int) -> None:
        self.github.show(branch=_answers.BRANCH, rules=build.REQUIRED,
                         checks=watch.results(done))

    def settings(self, delivery: dict) -> None:
        (self.install / "derived_skills_config.json").unlink(missing_ok=True)
        own = self.install.parent / ".claude" / "skills_config.json"
        own.parent.mkdir(exist_ok=True)
        own.write_text(json.dumps({"github_delivery": delivery}), encoding="utf-8")

    def driver(self, mode: str, *args: str) -> str:
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(DRIVER), mode, str(self.install),
             str(ANSWERS), *args], cwd=self.project.workspace, capture_output=True,
            encoding="utf-8", errors="replace", timeout=180)
        assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
        return done.stdout

    def start(self) -> None:
        """`run build-feature` as the person does it; return when the run waits."""
        out = self.driver("start", "run", "build-feature", _answers.AC_ID)
        self.run_id = json.loads(out.strip().splitlines()[-1])["run_id"]
        watch.until(self.settled, "the run to leave running")
        assert self.record().status.value == "waiting_host", (
            self.record().failure, self.log("worker.log")[-3000:])

    def settled(self) -> bool:
        return self.record().status.value != "running"

    def record(self) -> Any:
        return self.project.store().get_run(self.run_id)

    def run_dir(self) -> Path:
        return self.project.log_root / "runs" / self.run_id

    def log(self, name: str) -> str:
        path = self.run_dir() / name
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    def wakes(self) -> list[Any]:
        return [step for step in self.project.store().read_step_runs(self.run_id)
                if (step.node_id, step.outcome) == ("watch_merge", "completed")]

    def kill(self) -> None:
        watch.kill_folders(self.project.log_root, self.install)
