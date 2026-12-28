"""
MODULE: tests.kernel.integration.build_run.merge_question._step
GOAL: Watch the installed shared merge step from outside, and configure the GitHub account.
BUSINESS CONTEXT: BO-4600i-1-vii. The step answers with one JSON object and follows the account
    rule of BO-4500c-2.
ARCHITECTURE: Not a test module. The step's command line is the coder's choice, so the tests reach
    it through the run: observe() puts a recorder where the run finds scripts/merge_pr.py, which
    runs the deployed step beside it with the same arguments and passes on what it says.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.kernel.integration.build_run.merge_question import _support as mq

ACCOUNT = "ship-bot"

_RECORDER = '''import json, subprocess, sys
from pathlib import Path
real = Path(__file__).resolve().with_name("merge_pr_deployed.py")
changes = {changes!r}
if changes:  # somebody changes the pull request just before the step looks at it
    state = Path({state!r})
    data = json.loads(state.read_text(encoding="utf-8"))
    data["pulls"]["1602"].update(changes.get("pull", {{}}))
    data.update(changes.get("github", {{}}))
    state.write_text(json.dumps(data), encoding="utf-8")
done = subprocess.run([sys.executable, "-B", "-X", "utf8", str(real), *sys.argv[1:]],
                      capture_output=True, encoding="utf-8", errors="replace")
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "exit": done.returncode,
                          "stdout": done.stdout, "stderr": done.stderr}}) + "\\n")
sys.stdout.write(done.stdout)
sys.stderr.write(done.stderr)
sys.exit(done.returncode)
'''


def observe(run: mq.MergeRun, **changes: dict[str, Any]) -> Path:
    """Record every call of the merge step from now on; return the record's file."""
    step = run.project.install / "scripts" / "merge_pr.py"
    assert step.is_file(), "the install has no scripts/merge_pr.py"
    log = run.project.workspace.parent / "merge-step-calls.jsonl"
    step.rename(step.with_name("merge_pr_deployed.py"))
    step.write_text(_RECORDER.format(log=str(log), changes=changes,
                                     state=str(run.github.state)), encoding="utf-8")
    return log


def calls(log: Path) -> list[dict[str, Any]]:
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def name_account(run: mq.MergeRun, account: str) -> None:
    """Name the account in the project's install configuration, as github_delivery.account.

    Both places a reader may look get the same value: the project the install belongs to, and
    the workspace (ignored by git there, so the run sees no foreign change).
    """
    text = json.dumps({"github_delivery": {"account": account}})
    install = run.project.install
    (install / "derived_skills_config.json").unlink(missing_ok=True)
    for root in (install.parent, run.project.workspace):
        (root / ".claude").mkdir(exist_ok=True)
        (root / ".claude" / "skills_config.json").write_text(text, encoding="utf-8")
    exclude = run.project.workspace / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    with open(exclude, "a", encoding="utf-8") as ignored:
        ignored.write("\n.claude/\n")


def reasons(run: mq.MergeRun, *, asked: str, submitted: Any = None) -> str:
    """Everything the run says after the answer: status, failure, newer questions, refusal.

    The answered question is left out: it may already name what stands in the way.
    """
    record = run.record()
    said = [record.last_status_change.why if record.last_status_change else "",
            record.failure.model_dump_json() if record.failure else "",
            *(item["question"] for item in run.listed() if item["interaction_id"] != asked)]
    if submitted and submitted[0] != 0:
        said.append(json.dumps(submitted[1]))
    return "\n".join(said).lower()


_HOLD = '''import subprocess, sys, time
from pathlib import Path
real = Path(__file__).resolve().with_name("merge_pr_deployed.py")
held, release = Path({held!r}), Path({release!r})
if not held.exists():  # only the first call waits
    held.write_text("held", encoding="utf-8")
    end = time.monotonic() + 60
    while not release.exists() and time.monotonic() < end:
        time.sleep(0.1)
done = subprocess.run([sys.executable, "-B", "-X", "utf8", str(real), *sys.argv[1:]],
                      capture_output=True, encoding="utf-8", errors="replace")
sys.stdout.write(done.stdout)
sys.stderr.write(done.stderr)
sys.exit(done.returncode)
'''


def hold_first_call(run: mq.MergeRun) -> tuple[Path, Path]:
    """Stop the first merge step before it looks; return (it is there, let it go on)."""
    step = run.project.install / "scripts" / "merge_pr.py"
    held, release = (run.project.workspace.parent / name for name in ("step-held", "step-go"))
    step.rename(step.with_name("merge_pr_deployed.py"))
    step.write_text(_HOLD.format(held=str(held), release=str(release)), encoding="utf-8")
    return held, release
