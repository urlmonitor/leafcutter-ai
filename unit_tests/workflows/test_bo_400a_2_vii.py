"""
MODULE: unit_tests/workflows/test_bo_400a_2_vii.py
AC: BO-400a-2-vii -- the command a build route prescribes for closing a ticket names a
    set_ticket_status.py that exists in the work's own tree in a consumer install.
Drives both twin drivers through the real driver harness, reads the ticket-completion-write
dispatch's prompt, renders the command's {{config.output_root}} the way the build renders a
workflow, then runs the real build_workflow_tools deploy into a temp consumer's output root and
checks the prescribed file is there. A second test scans every agent and skill template for a
prescribed set_ticket_status.py invocation and requires the deployed location.
Red baseline: the drivers prescribed "python3 scripts/set_ticket_status.py", a path that exists
only in the package's own checkout; in DIAGraph (2026-12-09) one closer ran the submodule copy and
the next refused "does not exist in the epic worktree".

DECISION HISTORY
====================================================================
- 2026-12-09 [test-writer/BO-400a-2-vii]: Created the red baseline. (#TICKETLESS reason=quick-fix-ac-first)
====================================================================
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[1]
for _p in (_HERE.parent / "prompt_assembly", _REPO / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _driver_harness as H  # noqa: E402
import build_phases  # noqa: E402
from template_compiler import inject_config  # noqa: E402

CONSUMER_OUTPUT_ROOT = ".leafcutter"
_COMMAND_RE = re.compile(r"python3? (\S*set_ticket_status\.py)\b")
_DEPLOYED_PREFIX = "{{config.output_root}}/scripts/set_ticket_status.py"

pytestmark = pytest.mark.skipif(not H.node_available(), reason="node is not on PATH")


def _prescribed_script(driver: str, worktree: Path) -> str:
    """Drive one ticket to completion and return the script path the completion write prescribes."""
    phases = ["python-coder", "pr-reviewer"]
    path = H.write_ticket_record(str(worktree), "01_ticket.md", phases,
                                 extra_frontmatter={"component": "build-orchestration"})
    scenario = H.single_ticket_scenario(
        str(worktree), path, {"title": "close", "phases": phases, "has_test_requirements": True})
    obs = H.run_driver(H.TWIN_DRIVERS[driver], scenario)
    assert obs["error"] is None, obs["error"]
    writes = [w for w in (obs.get("writes") or []) if w.get("label") == "ticket-completion-write"]
    assert len(writes) == 1, writes
    match = _COMMAND_RE.search(writes[0].get("prompt") or "")
    assert match, writes[0].get("prompt")
    return match.group(1)


@pytest.mark.parametrize("driver", list(H.TWIN_DRIVERS))
def test_prescribed_close_command_resolves_in_a_built_consumer(driver, tmp_path):
    # covers: BO-400a-2-vii
    # angle: deployed
    # must_catch: the completion write names scripts/set_ticket_status.py, which a consumer never has
    worktree = (tmp_path / "consumer").resolve()
    worktree.mkdir()
    script = Path(inject_config(_prescribed_script(driver, worktree), {"output_root": CONSUMER_OUTPUT_ROOT}))
    assert script.is_absolute(), f"{driver}: the close command is not anchored on the work's tree: {script}"
    assert script.resolve().is_relative_to(worktree), f"{driver}: {script} is outside the work's tree {worktree}"
    build_phases.build_workflow_tools(worktree / CONSUMER_OUTPUT_ROOT, {}, dry_run=False, force=True)
    assert script.is_file(), f"{driver}: the build deploys no file at the prescribed {script}"


def test_every_template_prescription_names_the_deployed_script():
    # covers: BO-400a-2-vii
    # angle: boundary
    # must_catch: only the drivers fixed while the closer's own protocol still prescribes scripts/
    stale = []
    for template in sorted((_REPO / "templates").glob("**/*.md")):
        for lineno, line in enumerate(template.read_text(encoding="utf-8").splitlines(), start=1):
            for match in _COMMAND_RE.finditer(line):
                if not match.group(1).endswith(_DEPLOYED_PREFIX):
                    stale.append(f"{template.relative_to(_REPO).as_posix()}:{lineno}: {match.group(0)}")
    assert not stale, "prescriptions that name no deployed set_ticket_status.py:\n" + "\n".join(stale)
