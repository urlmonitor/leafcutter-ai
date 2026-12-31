"""
MODULE: unit_tests/workflows/_bo4500c5i_support.py
GOAL: Shared drivers for the BO-4500c-5-i tests (plan-feature delivers its authoring branch through the shared
    review step open_pr.py). Not collected: no tests here.
ARCHITECTURE:
    - deliver() runs the REAL deliverAuthoringBranch of plan-feature.js in isolation (run_isolated_e2, the
      BO-4500a-5-ii precedent) with a scripted reply for the one `deliver-authoring-branch` dispatch and returns
      the route's result plus every dispatch (label, agent type, prompt) it made.
    - the prompt carries no command line (ADR-070 2.4); real_step_argv() builds what the agent would run, so the
      composed title and description can still be fed to the REAL step.
    - the real-step world (workspace repo, bare origin, stand-in gh) comes from the BO-4500c-4 support.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(UNIT))
sys.path.insert(0, str(UNIT / "scripts" / "open_pr" / "review"))

from _plan_feature_e2_runner import run_isolated_e2  # noqa: E402
import _bo4500c_4_support as R  # noqa: E402, F401  (re-exported: the tests use B.R)

REPO_ROOT = UNIT.parent
PLAN_FEATURE = REPO_ROOT / "templates" / "workflows-js" / "plan-feature.js"
BRANCH = "ac/bo-9999-demo"
ACS = ["BO-9999", "BO-9999-a"]
COMPONENT = "build-orchestration"
PRIORITY = "high"
STEP = "open_pr.py"
MARKER = "Dispatched by a route: the route's own gate has been passed."
BLOCK = re.compile(r"BEGIN-[A-Z-]+\n(.*?)\nEND-[A-Z-]+", re.DOTALL)
OPENED = {"status": "opened", "reason_code": None, "reason": None, "pr_number": 61,
          "pr_url": "https://github.com/octo/demo/pull/61", "path_used": "cli"}
REUSED = {"status": "reused", "reason_code": None, "reason": None, "pr_number": 42,
          "pr_url": "https://github.com/octo/demo/pull/42", "path_used": "existing"}
REFUSED = {"status": "refused", "reason_code": "policy_protected_branch",
           "reason": "main is a protected branch", "pr_number": None, "pr_url": None}
FAILED = {"status": "failed", "reason_code": "step_push_rejected",
          "reason": "git push of ac/bo-9999-demo failed", "pr_number": None, "pr_url": None}


def envelope(answer, status: str = "ok") -> dict:
    """The pull-request agent's reply envelope (BO-4500c-5-v): the step's answer verbatim in review_answer."""
    return {"status": status, "review_answer": answer, "earlier_answers": []}


def deliver(reply, worktree: str = "/wt") -> dict:
    """Run deliverAuthoringBranch for BRANCH; returns {res, calls: [{label, agentType, prompt}]}."""
    driver = textwrap.dedent(f"""
        const calls = [];
        const reply = {json.dumps(reply)};
        const agent = async (prompt, opts) => {{
            calls.push({{ label: (opts && opts.label) || '', agentType: (opts && opts.agentType) || '', prompt }});
            return reply;
        }};
        const log = () => {{}};
        (async () => {{
            const res = await deliverAuthoringBranch({json.dumps(BRANCH)}, {json.dumps(worktree)},
                {json.dumps(ACS)}, {json.dumps(COMPONENT)}, {json.dumps(PRIORITY)});
            process.stdout.write(JSON.stringify({{ res, calls }}));
        }})().catch(err => {{ process.stderr.write(String(err)); process.exit(1); }});
    """)
    return json.loads(run_isolated_e2(["deliverAuthoringBranch"], driver, timeout=30))


def the_prompt(out: dict) -> str:
    """The one delivery dispatch's prompt (an assertion when there is not exactly one)."""
    delivery = [c for c in out["calls"] if c["label"] == "deliver-authoring-branch"]
    assert len(delivery) == 1, out["calls"]
    return delivery[0]["prompt"]


def blocks(prompt: str) -> list[str]:
    """The texts between BEGIN-<X> / END-<X> marker lines (the description and the title)."""
    return BLOCK.findall(prompt)


def composed_texts(prompt: str) -> tuple[str, str]:
    """(title, body) as plan-feature composed them, found among the prompt's marker blocks."""
    found = blocks(prompt)
    title = [b for b in found if b.startswith("chore(ac)")]
    body = [b for b in found if "## Summary" in b]
    assert len(title) == 1 and len(body) == 1, found
    return title[0], body[0]


def command_lines(prompt: str) -> list[str]:
    """Every line of the prompt that reads as a command line (a program name first), the step name anywhere."""
    program = re.compile(r"^\s*(?:\$\s*)?(?:python3?|git|gh|sh|bash|env|cd)\b")
    return [ln for ln in prompt.splitlines() if program.match(ln) or STEP in ln or "--title-file" in ln]


def real_step_argv(install_root: Path, workspace: Path, title_file: Path, body_file: Path) -> list[str]:
    """The argv an agent builds for the real step from the workspace and the two files it wrote."""
    step = Path(install_root) / "scripts" / STEP
    return [sys.executable, str(step), "--workspace", str(workspace),
            "--title-file", str(title_file), "--body-file", str(body_file)]


def shared_block_registry() -> set[str]:
    """Every shared-block name the package registers: a `_shared/<name>.js` source or a hand-kept declaration."""
    shared = REPO_ROOT / "templates" / "workflows-js" / "_shared"
    sources = {p.stem.upper() for p in shared.glob("*.js")}
    hand_kept = set(json.loads((shared / "hand-kept.json").read_text(encoding="utf-8")))
    return sources | hand_kept


def shared_block_names(source: str) -> set[str]:
    """Names of the shared-block marker pairs a workflow source carries (`// NAME-START` lines)."""
    return set(re.findall(r"^// ([A-Z][A-Z0-9-]*)-START[ \t]*$", source, re.MULTILINE))
