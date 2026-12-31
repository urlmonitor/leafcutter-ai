"""
MODULE: unit_tests/ac_store/test_acs_1800c_5.py
GOAL: Guard ACS-1800c-5 - every runnable step of docs/how-to/change-a-requirement-field.md, run in
    document order against frozen copies of the real records ACS-200e and ACS-1100a-4-i in a
    temporary git repository, produces the outcome the guide states for it.
BUSINESS CONTEXT: The runnable blocks and their stated outcomes are read from the real guide:
    each runnable ```bash block is preceded by an ``<!-- expect-outcome: <name> -->`` marker, and
    where the guide also prints the JSON answer, that printed ``outcome`` must agree with the
    marker.  The deployed ``.leafcutter/scripts/ac_store/`` layout is built in the temporary repo
    by copying the source scripts and config (the workspace's own .leafcutter copy may be stale).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

from _ac_record_support import copy_install_layout, frozen  # noqa: E402
from _via_writer_done_proof import make_proof_tree  # noqa: E402

HOW_TO = REPO_ROOT / "docs" / "how-to" / "change-a-requirement-field.md"
_MARKER = re.compile(r"<!-- expect-outcome: ([a-z_]+) -->\n```bash\n(.*?)\n```", re.DOTALL)
_JSON_FENCE = re.compile(r"```json\n(.*?)\n```", re.DOTALL)
_PROOF_TEST = ('def test_acs_200e_proof():\n    # covers: ACS-200e\n    assert True\n')


def runnable_steps(text: str) -> list[tuple[str, str, str | None]]:
    """Return (stated outcome, command, outcome printed in the guide's JSON answer or None) in order."""
    matches = list(_MARKER.finditer(text))
    steps = []
    for idx, match in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        fence = _JSON_FENCE.search(text, match.end(), end)
        printed = json.loads(fence.group(1))["outcome"] if fence else None
        steps.append((match.group(1), match.group(2), printed))
    return steps


def _outcome_of(stdout: str, known: frozenset) -> str:
    """The outcome a step printed: the JSON ``outcome`` or, for a printed line, its first outcome word."""
    text = stdout.strip()
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        doc = None
    if isinstance(doc, dict):
        return doc["outcome"]
    for token in text.split():
        if token in known:
            return token
    return f"<no outcome in output: {text[:200]!r}>"


def _build_repo(root: Path) -> Path:
    """A git repo with the deployed layout, the two frozen records and a passing ACS-200e proof test."""
    store = root / "docs" / "acceptance-criteria" / "ac-store"
    store.mkdir(parents=True)
    for ac_id in ("ACS-200e", "ACS-1100a-4-i"):
        (store / f"{ac_id}.yaml").write_bytes(frozen(ac_id))
    copy_install_layout(root / ".leafcutter")
    make_proof_tree(root, ["ACS-200e"])
    # The guide's own add-item example names this test file; make it a real passing proof too.
    (root / "unit_tests" / "test_acs_200e_proof.py").write_text(_PROOF_TEST, encoding="utf-8")
    return root


def test_each_runnable_step_in_the_how_to_produces_the_outcome_the_guide_states(tmp_path):
    # covers: ACS-1800c-5
    # angle: reachability
    """AC-5: run every runnable step of the guide, in order, from the root of a temporary git repo;
    each step's printed outcome equals the outcome the guide states for it.  Wrong versions caught:
    a changed marker or printed answer in the guide, a command whose real outcome differs, a runnable
    block added without a marker (the count of bash blocks that call python3 must equal the marker count)."""
    from _ac_record_answer import OUTCOMES  # noqa: PLC0415

    text = HOW_TO.read_text(encoding="utf-8")
    steps = runnable_steps(text)
    runnable_blocks = re.findall(r"```bash\n(python3 .*?)\n```", text, re.DOTALL)
    assert len(steps) == len(runnable_blocks) and len(steps) >= 10, (len(steps), len(runnable_blocks))

    root = _build_repo(tmp_path / "repo")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python3").symlink_to(sys.executable)
    env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}

    failures = []
    for number, (stated, command, printed) in enumerate(steps, start=1):
        if printed is not None and printed != stated:
            failures.append(f"step {number}: marker says {stated} but the guide's printed answer says {printed}")
        proc = subprocess.run(["bash", "-c", command], cwd=str(root), capture_output=True, text=True,
                              timeout=120, check=False, env=env)
        got = _outcome_of(proc.stdout, OUTCOMES)
        if got != stated:
            failures.append(f"step {number}: guide states {stated}, run gave {got}; command: {command[:90]!r}; "
                            f"stderr: {proc.stderr[-200:]!r}")
    assert not failures, "\n".join(failures)
