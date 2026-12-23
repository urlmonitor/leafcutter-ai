"""
MODULE: unit_tests/workflows/_bo4500c5i_support.py
GOAL: Shared drivers for the BO-4500c-5-i tests (plan-feature delivers its authoring branch through the shared
    review step open_pr.py). Not collected: no tests here.
ARCHITECTURE:
    - deliver() runs the REAL deliverAuthoringBranch of plan-feature.js in isolation (run_isolated_e2, the
      BO-4500a-5-ii precedent) with a scripted reply for the one `deliver-authoring-branch` dispatch and returns
      the route's result plus every dispatch (label, agent type, prompt) it made.
    - runnable_argv() turns the open_pr.py command line the dispatch tells the agent to run into a real argv for
      the REAL step (the agent's own job: it substitutes the scratch files it wrote).
    - the real-step world (workspace repo, bare origin, stand-in gh) comes from the BO-4500c-4 support.
"""

from __future__ import annotations

import json
import re
import subprocess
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
OUTPUT_ROOT = "{{config.output_root}}"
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


def step_lines(prompt: str) -> list[str]:
    """Every line of the prompt that names the step, whatever else it carries (a second mention is a second run)."""
    return [ln for ln in prompt.splitlines() if STEP in ln]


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


def option_value(command: str, name: str) -> str | None:
    """The quoted value after `name` in a command line, or None."""
    match = re.search(re.escape(name) + r'\s+("(?:[^"\\]|\\.)*"|\'[^\']*\'|\S+)', command)
    return match.group(1) if match else None


def decode_command(line: str) -> list[str]:
    """The words a real POSIX shell hands to the program of `python3 <rest>`, the step path included.

    shlex is not used: in double quotes it keeps `\\$` and `\\``` as written, while a shell gives `$` and a
    backtick back, so it cannot tell a correctly escaped path from a wrong one. `sh` runs `printf` over the same
    words, NUL-separated, so nothing is executed.
    """
    head, _, rest = line.partition(" ")
    assert head == "python3", line
    done = subprocess.run(["sh", "-c", "printf '%s\\0' " + rest], capture_output=True, check=False)
    assert done.returncode == 0, (line, done.stderr)
    return [head, *done.stdout.decode("utf-8").split("\0")[:-1]]


def command_tokens(command: str, install_root: Path | str = "/install") -> list[str]:
    """The whole dispatched command line decoded as a shell does (step path included), placeholder filled."""
    return decode_command(command.replace(OUTPUT_ROOT, str(install_root)))


def parsed_option(command: str, name: str) -> str | None:
    """The shell-decoded value after option `name` (the exact string the step's parser receives), or None."""
    tokens = command_tokens(command)
    return tokens[tokens.index(name) + 1] if name in tokens[:-1] else None


def runnable_argv(prompt: str, install_root: Path, title_file: Path, body_file: Path) -> list[str]:
    """The real argv for the dispatched command: every token passed through unchanged, so the real parser sees
    any option the route added; only the interpreter name and the two scratch-file placeholders are substituted."""
    lines = step_lines(prompt)
    assert len(lines) == 1, lines
    tokens = command_tokens(lines[0], install_root)
    assert tokens[0] == "python3", tokens
    argv = [sys.executable, *tokens[1:]]
    for option, scratch in (("--title-file", title_file), ("--body-file", body_file)):
        assert option in argv[:-1], (option, argv)
        argv[argv.index(option) + 1] = str(scratch)
    return argv


def shared_block_registry() -> set[str]:
    """Every shared-block name the package registers: a `_shared/<name>.js` source or a hand-kept declaration."""
    shared = REPO_ROOT / "templates" / "workflows-js" / "_shared"
    sources = {p.stem.upper() for p in shared.glob("*.js")}
    hand_kept = set(json.loads((shared / "hand-kept.json").read_text(encoding="utf-8")))
    return sources | hand_kept


def shared_block_names(source: str) -> set[str]:
    """Names of the shared-block marker pairs a workflow source carries (`// NAME-START` lines)."""
    return set(re.findall(r"^// ([A-Z][A-Z0-9-]*)-START[ \t]*$", source, re.MULTILINE))
