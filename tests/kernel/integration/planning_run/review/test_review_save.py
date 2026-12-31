"""DK-900d-1, second review: what is committed is what was approved (M1) and every refusal
names what the person can do (W4, W5)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.review import _seeds
from tests.kernel.integration.planning_run.review._seeds import seeded

__all__ = ["seeded"]

pytestmark = pytest.mark.shared_layout_reader

_GENERATOR = "docs/product-truth/scripts/generate_product_truth.py"
_DERIVED = "docs/product-truth/derived.txt"
_WRITES_AFTER_APPROVAL = f'''from pathlib import Path
root = Path(__file__).resolve().parents[3]
approved = any("priority: high" in path.read_text(encoding="utf-8")
               for path in (root / "docs/acceptance-criteria").rglob("*.yaml"))
if approved:
    (root / "{_DERIVED}").write_text("derived\\n", encoding="utf-8")
'''


def _during_the_generator(monkeypatch, edit):
    """A person edits the workspace while a generator of the next steps runs."""
    from kernel.graphs import runtime

    real, seen = runtime.run_code_step, []

    def spy(script, arguments, **keywords):
        if str(script).endswith("generate_product_truth.py"):
            seen.append(Path(keywords["cwd"]))
            edit()
        return real(script, arguments, **keywords)

    monkeypatch.setattr(runtime, "run_code_step", spy)
    return seen


@pytest.mark.parametrize("target", ["other", "listed", "parent"])
def test_an_edit_during_the_final_save_is_never_committed(seeded, monkeypatch, target):
    # covers: DK-900d-1
    # angle: failure
    project = seeded(_seeds.generator, _seeds.stored_child)
    sup.scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome = sup.advance_to(project, sup.start(project), "test_design")
    listed = next(path for path in outcome.gate.paths if not path.endswith("920a.yaml"))
    path = {"other": project.records()["UXP-920a-1"][0],
            "listed": project.workspace / listed,
            "parent": project.records()["UXP-920a"][0]}[target]
    commits = len(project.commits())
    seen = _during_the_generator(monkeypatch, lambda: path.write_bytes(
        path.read_bytes() + b"# half-finished, not approved\n"))

    outcome = sup.answer(project, outcome)

    assert seen, "the generator ran, so the edit happened"
    failure = project.record().failure
    assert (outcome.status, failure.node) == ("failed", "save_test_design")
    assert failure.code in ("changed_since_approval", "unapproved_store_changes")
    assert len(project.commits()) == commits
    assert b"half-finished" in path.read_bytes(), "the person's edit is kept"


def test_generated_files_come_from_the_copy_and_are_committed(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    project = seeded(lambda root: _seeds._write(root / _GENERATOR, _WRITES_AFTER_APPROVAL))
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), "test_design")
    seen = _during_the_generator(monkeypatch, lambda: None)

    outcome = sup.answer(project, outcome)

    assert outcome.status == "completed", project.record().failure
    assert seen and all(cwd != project.workspace.resolve() for cwd in seen)
    assert _DERIVED in project.commits()[-1]["paths"]
    assert (project.workspace / _DERIVED).read_text(encoding="utf-8") == "derived\n"


@pytest.mark.parametrize("stage", ["mockdata", "po"])
def test_a_rewritten_file_says_how_to_go_on(project, monkeypatch, stage):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), stage)
    path = outcome.gate.paths[0]
    project.answer_commits_with("hook_failed")
    sup.answer(project, outcome)
    target = project.workspace / path
    target.write_bytes(target.read_bytes() + b"\n")
    (project.workspace.parent / "commit-answer.json").unlink()
    module = sup.graph()

    module.continue_planning_run(sup.RUN_ID, install_root=project.install)

    failure = project.record().failure
    assert failure.code == "changed_since_approval"
    assert path in failure.remedy and "continue" in failure.remedy
    if stage == "po":
        assert "delete" in failure.remedy
        target.unlink()
    else:
        assert f"git checkout -- {path}" in failure.remedy
        sup.git(project.workspace, "checkout", "--", path)
    outcome = module.continue_planning_run(sup.RUN_ID, install_root=project.install)
    assert outcome.status == "waiting_human", project.record().failure


def test_every_gate_can_be_approved_with_autocrlf(project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.git(project.workspace, "config", "core.autocrlf", "true")
    sup.scenario(project, monkeypatch)

    outcome, gates = sup.run_to_end(project)

    assert outcome.status == "completed" and len(gates) >= 4


def test_an_edit_while_the_approval_step_runs_is_never_committed(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), "test_design")
    path = outcome.gate.paths[0]
    listed = project.workspace / path
    commits = len(project.commits())
    from kernel.graphs import runtime

    real, seen = runtime.run_code_step, []

    def spy(script, arguments, **keywords):
        answer = real(script, arguments, **keywords)
        if str(script).endswith("approve_acs.py"):
            seen.append(Path(keywords["cwd"]))
            listed.write_bytes(listed.read_bytes() + b"# half-finished, not approved\n")
            monkeypatch.setattr(runtime, "run_code_step", real)
        return answer

    monkeypatch.setattr(runtime, "run_code_step", spy)

    outcome = sup.answer(project, outcome)

    assert seen and seen[0] != project.workspace.resolve(), "approval runs in a copy"
    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "save_test_design", "changed_since_approval")
    assert len(project.commits()) == commits
    assert b"half-finished" in listed.read_bytes(), "the person's edit is kept"

    sup.git(project.workspace, "checkout", "--", path)
    outcome = sup.graph().continue_planning_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "completed", project.record().failure
    saved = project.commits()[-1]["files"][path]
    assert "half-finished" not in saved and "readiness: approved" in saved
