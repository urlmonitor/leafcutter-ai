"""DK-900d-2-iv: only a verdict on the draft goes back to its author, and without local paths.

The scripts of these projects really run; a crash is a script that really breaks.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_iv_gives_back import (
    _asked, _refuse,
)
from tests.kernel.integration.planning_run.review import _seeds
from tests.kernel.integration.planning_run.review._seeds import seeded  # noqa: F401  (fixture)

pytestmark = pytest.mark.shared_layout_reader

SCRIPTS = "docs/product-truth/scripts"
GENERATOR, VALIDATOR = (
    f"{SCRIPTS}/generate_product_truth.py", f"{SCRIPTS}/validate_product_truth.py")
CRASH = "import not_installed_here\n"
#: What the store's validator does when an input is missing: exit 1 without a FAIL line.
INCOMPLETE = "import sys\nprint('INCOMPLETE: 1 of 9 checks could not run', file=sys.stderr)\nsys.exit(1)\n"
#: A finding that names the file by its whole path, then a traceback.
REFUSES = (
    "from pathlib import Path\nimport sys\n"
    "path = next((Path.cwd() / 'docs/product-truth/mock-data').rglob('*.mock.json'))\n"
    "print(f'FAIL: [schema] {path}: price is missing; see {Path.home() / \"kept\" / \"lib.py\"}'"
    " ' and /opt/tools/kept/rules.py and D:/tools/kept/rules.py', file=sys.stderr)\n"
    "raise RuntimeError('after the finding')\n")
#: How the validator says that it cannot run at all: a FAIL line and exit code 2.
CANNOT_RUN = (
    "import sys\nprint('FAIL: jsonschema is required but is not installed', file=sys.stderr)\n"
    "sys.exit(2)\n")
_RAISES = """
import sys
sys.path.insert(0, {folder!r})
import requirement_rule_check as check
class Broken:
    NAME = "broken"
    @staticmethod
    def evaluate_record(ctx, record):
        raise OSError("no such file: C:/somewhere/rules.json")
check.FAMILIES.append(Broken)
sys.exit(check.main())
"""


def _script(path: str, text: str) -> Any:
    return lambda root: _seeds._write(root / path, text)


@pytest.mark.parametrize("path, text", [
    (GENERATOR, CRASH), (VALIDATOR, CRASH), (VALIDATOR, INCOMPLETE),
    (VALIDATOR, CANNOT_RUN),
], ids=["generator", "validator", "incomplete", "cannot-run"])
def test_a_truth_script_that_breaks_costs_no_author_call(
        seeded, monkeypatch, path, text):  # noqa: F811
    # covers: DK-900d-2-iv
    # angle: discrimination
    project = seeded(_script(path, text))
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert (outcome.status, project.record().failure.code) == (
        "failed", "product_truth_check_unanswered")
    assert len(_asked(project, "mockdata")) == 1


def test_a_finding_of_the_validator_goes_back_without_a_local_path(
        seeded, monkeypatch):  # noqa: F811
    # covers: DK-900d-2-iv
    # angle: real_artifact
    from kernel.graphs import runtime

    project = seeded(_script(VALIDATOR, REFUSES))
    sup.scenario(project, monkeypatch)
    real, checked = runtime.run_code_step, []

    def bounded(script: Path, *args: Any, **keywords: Any) -> Any:
        checked.append(script.name)
        assert len(checked) < 20, "the drafts are given back without end"
        return real(script, *args, **keywords)

    monkeypatch.setattr(runtime, "run_code_step", bounded)

    outcome = sup.start(project)

    asked = _asked(project, "mockdata")
    assert (outcome.status, project.record().failure.code, len(asked)) == (
        "failed", "product_truth_invalid", 3)
    told = asked[1].split("## check_findings\n", 1)[1]
    assert "price is missing" in told and ".mock.json" in told
    assert "Traceback" not in told and "after the finding" not in told
    for folder in (project.install, project.workspace, Path.home()):
        assert str(folder) not in told and folder.as_posix() not in told
    assert "rules.py" in told and "/opt" not in told and "D:" not in told


def test_a_rule_source_that_cannot_be_read_costs_no_author_call(
        seeded, monkeypatch):  # noqa: F811
    # covers: DK-900d-2-iv
    # angle: discrimination
    """The rule check answers with a report, but its finding is about its own source."""
    project = seeded(lambda root: _seeds._write(root / "docs/components.json", "{"))
    sup.scenario(project, monkeypatch)

    outcome = sup.answer(project, sup.start(project))

    assert (outcome.status, project.record().failure.code) == ("failed", "rule_check_unanswered")
    assert "components.json" in project.record().failure.remedy
    assert len(_asked(project)) == 1


def test_a_rule_that_crashes_on_a_record_costs_no_author_call(project, monkeypatch, tmp_path):
    # covers: DK-900d-2-iv
    # angle: seam
    """The real rule check with one more rule that raises: its report calls the record failed."""
    from kernel.graphs import runtime

    sup.scenario(project, monkeypatch)
    real = runtime.run_code_step
    broken = tmp_path / "with_a_broken_rule.py"

    def run(script: Path, *args: Any, **keywords: Any) -> Any:
        if script.name == "requirement_rule_check.py":
            broken.write_text(_RAISES.format(folder=str(script.parent)), encoding="utf-8")
            script = broken
        return real(script, *args, **keywords)

    monkeypatch.setattr(runtime, "run_code_step", run)

    outcome = sup.answer(project, sup.start(project))

    failure = project.record().failure
    assert (outcome.status, failure.code) == ("failed", "rule_check_unanswered")
    assert "'broken' raised OSError" in failure.remedy and len(_asked(project)) == 1


def test_a_damaged_surface_map_costs_no_author_call(project, monkeypatch, tmp_path):
    # covers: DK-900d-2-iv
    # angle: seam
    """The real rule check with a map it cannot read: it reports that on every record."""
    from kernel.graphs import runtime

    sup.scenario(project, monkeypatch)
    real = runtime.run_code_step
    damaged = tmp_path / "surface_craft_map.yaml"
    damaged.write_text("entries: [", encoding="utf-8")

    def run(script: Path, arguments: list[str], **keywords: Any) -> Any:
        if script.name == "requirement_rule_check.py":
            arguments = [*arguments, "--surface-map", str(damaged)]
        return real(script, arguments, **keywords)

    outcome = sup.advance_to(project, sup.start(project), "ba")
    monkeypatch.setattr(runtime, "run_code_step", run)

    outcome = sup.answer(project, outcome)

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "check_itpo", "rule_check_unanswered")
    assert "rule source unreadable" in failure.remedy and len(_asked(project, "itpo")) == 1


@pytest.mark.parametrize("code, again", [
    ("product_truth_invalid", 1), ("tree_limit_exceeded", 1), ("proposes_stored_id", 1),
    ("analyst_takes_one_parent", 1), ("rule_check_failed", 1),
    ("product_truth_generate_failed", 0), ("a_code_nobody_named", 0),
])
def test_only_a_named_verdict_is_given_back(project, monkeypatch, code, again):
    # covers: DK-900d-2-iv
    # angle: discrimination
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 1, code=code)

    outcome = sup.answer(project, sup.start(project))

    assert outcome.status == ("waiting_human" if again else "failed")
    assert len(_asked(project)) == 1 + again


def test_the_count_and_the_new_attempt_are_one_checkpoint(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: failure
    """A process may die between any two checkpoints, so none may hold one without the other."""
    from kernel.graphs import runtime
    from kernel.graphs.planning import drive
    from kernel.graphs.planning.graph import build_planning_graph

    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 2)
    sup.answer(project, sup.start(project))
    env = drive.run_env(project.install, sup.RUN_ID)

    async def history() -> list[dict[str, Any]]:
        async with runtime.open_run_checkpoint(env.run_dir, env.run_id) as (saver, config):
            graph = build_planning_graph(env).compile(checkpointer=saver)
            return [state.values async for state in graph.aget_state_history(config)]

    seen = [(values["redraft"]["attempt"], (values.get("given_back") or {}).get("po", 0))
            for values in asyncio.run(history()) if values.get("redraft")]
    assert seen and set(seen) <= {(2, 1), (3, 2)}


def test_a_later_stage_is_recorded_from_its_first_attempt(project, monkeypatch):
    # covers: DK-900d-2-iv
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _refuse(monkeypatch, 2, "po")
    outcome = sup.advance_to(project, sup.start(project), "po")
    _refuse(monkeypatch, 1, "ba")

    sup.answer(project, outcome)

    (refused,) = [s for s in project.steps() if (s.node_id, s.outcome) == ("check_ba", "failed")]
    assert refused.output["author_attempt"] == 1
