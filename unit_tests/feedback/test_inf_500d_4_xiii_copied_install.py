"""
MODULE: test_inf_500d_4_xiii_copied_install
GOAL: Pin that the three log writers find their install's declaration when they are reached through an
    ordinary-directory COPY of the install's script directories, not a link into it.
AC: INF-500d-4-xiii (KI-FC-20261215: a workspace copy of scripts/feedback reads <workspace>/config).

REAL-ARTIFACT NOTE: the install is the deployed layout from ``_inf_500d_4_helpers.deploy_install``; the
    declaration is written by the REAL build helper (``h.declare``). The link locations the helper creates are
    then replaced with ordinary-directory copies, which is what the workspace maker's copy build produces.
    Each writer runs as a subprocess from its copy; the assertion reads where the record landed on disk.
    No build.py is spawned.
"""
# @ac-tag: INF-500d-4-xiii

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from unit_tests.feedback import _inf_500d_4_helpers as h

_AUDIT_NAME = "inline_work_guard.jsonl"
_CATEGORIES = "feedback_categories.yaml"


def _copied_project(
    base: Path, *, out_name: str = ".leafcutter", declare_root: bool = True,
) -> tuple[Path, Path, Path, Path]:
    """A project P whose three writer directories are ordinary copies of its output root O's.

    Returns ``(P, O, R, tmpdir)``. R is the declared operational log root, outside P (its holder exists, as a
    live enduring project does). ``out_name`` renames O so a hardcoded ``.leafcutter`` cannot find it.
    """
    tmpdir = base / "tmpdir"
    tmpdir.mkdir(exist_ok=True)
    holder = base / "enduring"
    holder.mkdir(exist_ok=True)
    log_root = holder / "debugging" / "logs"
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    if out_name != ".leafcutter":
        renamed = project / out_name
        out_root.rename(renamed)
        out_root = renamed
    if declare_root:
        h.declare(out_root, log_root)
    claude = project / ".claude"
    for link in ("skills", "hooks"):
        (claude / link).unlink()  # the helper's relative link into O
    shutil.copytree(out_root / "skills", claude / "skills", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(out_root / "hooks", claude / "hooks", ignore=shutil.ignore_patterns("__pycache__"))
    (project / "scripts").mkdir(exist_ok=True)
    shutil.copytree(out_root / "scripts" / "feedback", project / "scripts" / "feedback",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for copied in (claude / "skills", claude / "hooks", project / "scripts" / "feedback"):
        assert copied.is_dir() and not copied.is_symlink(), f"fixture: {copied} must be an ordinary directory"
    return project, out_root, log_root, tmpdir


def _submit_script(project: Path) -> Path:
    return project / "scripts" / "feedback" / "submit_feedback.py"


def _emit_script(project: Path) -> Path:
    return project / ".claude" / "skills" / "agent-telemetry" / "scripts" / "emit_event.py"


def _guard_script(project: Path) -> Path:
    return project / ".claude" / "hooks" / "inline_work_guard.py"


def _guard_payload(project: Path) -> str:
    return json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(project / "src" / "x.py")}})


def _run_submit(project: Path, tmpdir: Path):
    return h.run_py(_submit_script(project), h.submit_args(), project, tmpdir)


def _run_emit(project: Path, tmpdir: Path):
    return h.run_py(_emit_script(project), h.emit_args(), project, tmpdir)


def _run_guard(project: Path, tmpdir: Path, mode: str | None):
    (project / ".build-feature.lock").write_text("locked\n", encoding="utf-8")
    env = {"INLINE_WORK_GUARD_MODE": mode} if mode else None
    return h.run_py(_guard_script(project), [], project, tmpdir, stdin=_guard_payload(project), env_extra=env)


def _assert_all_three_land_under_log_root(project: Path, out_root: Path, log_root: Path, tmpdir: Path) -> None:
    declared = h.read_declaration(out_root)
    before = h.snapshot(project)

    submit = _run_submit(project, tmpdir)
    assert submit.returncode == 0, (
        f"submit_feedback.py from a copied install must succeed; exit {submit.returncode}, stderr:\n{submit.stderr}")
    feedback_id = submit.stdout.strip()
    assert feedback_id, f"the record identifier must be printed on stdout; stderr:\n{submit.stderr}"
    sink = Path(declared["feedback_sink"])
    assert sink.is_file(), f"no record in the declared feedback_sink {sink}; submit stderr:\n{submit.stderr}"
    assert any(rec.get("feedback_id") == feedback_id for rec in h.read_records(sink)), (
        f"id {feedback_id} is not in {sink}")

    emit = _run_emit(project, tmpdir)
    assert emit.returncode == 0, emit.stderr
    stream = Path(declared["operational_telemetry_stream"])
    assert stream.is_file(), f"no event in the declared telemetry stream {stream}; emit stderr:\n{emit.stderr}"
    events = h.read_records(stream)
    assert len(events) == 1 and events[0]["event_type"] == "agent_start", events

    guard = _run_guard(project, tmpdir, None)
    assert guard.returncode == 2, f"block mode must still block (exit 2); got {guard.returncode}: {guard.stderr}"
    audit = log_root / _AUDIT_NAME
    assert audit.is_file(), f"no audit record under the log root {log_root}; guard stderr:\n{guard.stderr}"
    records = h.read_records(audit)
    assert len(records) == 1 and records[0]["tool_name"] == "Write", records

    after = h.snapshot(project)
    new_under_project = sorted(after - before - {str(project / ".build-feature.lock")})
    assert not new_under_project, f"nothing may be created under P, but found: {new_under_project}"


def test_submit_feedback_from_a_copied_install_writes_to_the_declared_sink(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: real_artifact
    """P/scripts/feedback is an ordinary-directory copy of O/scripts/feedback; P/config holds no declaration.
    Running the copy with no --jsonl must exit 0, print the id, append the record to the declared
    feedback_sink under R and create nothing under P. Fails today because the copy resolves its config to
    P/config and refuses (or cannot load its categories) naming a path under P/config."""
    project, out_root, _log_root, tmpdir = _copied_project(tmp_path)
    assert not (project / "config" / "knowledge_sink.json").exists(), "fixture: P/config holds no declaration"
    declared = h.read_declaration(out_root)
    before = h.snapshot(project)

    proc = _run_submit(project, tmpdir)

    assert proc.returncode == 0, (
        f"the copied submit_feedback.py must find O's declaration; exit {proc.returncode}, stderr:\n{proc.stderr}")
    feedback_id = proc.stdout.strip()
    assert feedback_id, f"the record identifier must be printed on stdout; stderr:\n{proc.stderr}"
    sink = Path(declared["feedback_sink"])
    assert sink.is_file(), f"no record landed in the declared feedback_sink {sink}"
    records = [rec for rec in h.read_records(sink) if rec.get("feedback_id") == feedback_id]
    assert len(records) == 1, f"exactly one record with id {feedback_id} must be in {sink}"
    assert h.snapshot(project) == before, "nothing may be created under P"


def test_emit_event_from_a_copied_skills_directory_writes_to_the_declared_stream(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: real_artifact
    """P/.claude/skills is an ordinary-directory copy of O/skills. The copied emit_event.py, run with no
    --log, must append the event to the declared operational_telemetry_stream and create nothing under P.
    Fails today because the script reads <P>/.claude/config, which holds no declaration, and drops the event."""
    project, out_root, _log_root, tmpdir = _copied_project(tmp_path)
    declared = h.read_declaration(out_root)
    before = h.snapshot(project)

    proc = _run_emit(project, tmpdir)

    assert proc.returncode == 0, proc.stderr
    stream = Path(declared["operational_telemetry_stream"])
    assert stream.is_file(), f"no event landed in the declared stream {stream}; stderr:\n{proc.stderr}"
    events = h.read_records(stream)
    assert len(events) == 1 and events[0]["event_type"] == "agent_start", events
    assert h.snapshot(project) == before, "nothing may be created under P"


def test_inline_work_guard_from_a_copied_hooks_directory_writes_its_audit_under_the_log_root(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: real_artifact
    """P/.claude/hooks is an ordinary-directory copy of O/hooks. The copied guard, run with a build lock, must
    append exactly one audit record to <R>/inline_work_guard.jsonl and create nothing under P. Fails today
    because the guard reads <P>/.claude/config, warns and writes no record."""
    project, _out_root, log_root, tmpdir = _copied_project(tmp_path)
    before = h.snapshot(project)

    proc = _run_guard(project, tmpdir, None)

    assert proc.returncode == 2, f"block mode must still block (exit 2); got {proc.returncode}: {proc.stderr}"
    audit = log_root / _AUDIT_NAME
    assert audit.is_file(), f"no audit record under the declared log root {log_root}; stderr:\n{proc.stderr}"
    records = h.read_records(audit)
    assert len(records) == 1, records
    assert records[0]["tool_name"] == "Write" and records[0]["mode"] == "block", records[0]
    new_under_project = sorted(h.snapshot(project) - before - {str(project / ".build-feature.lock")})
    assert not new_under_project, f"nothing may be created under P, but found: {new_under_project}"


def test_copied_writers_find_an_output_root_not_named_leafcutter(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: boundary
    """Same three copied layouts with O renamed to P/.tools. All three writers must still land under R. A
    fix that hardcodes ``.leafcutter`` cannot find P/.tools/config/knowledge_sink.json and stays red."""
    project, out_root, log_root, tmpdir = _copied_project(tmp_path, out_name=".tools")
    assert out_root.name == ".tools" and not (project / ".leafcutter").exists(), "fixture: renamed output root"

    _assert_all_three_land_under_log_root(project, out_root, log_root, tmpdir)


def _assert_refused(project: Path, tmpdir: Path, before: set[str], declarations: list[Path]) -> None:
    submit = _run_submit(project, tmpdir)
    assert submit.returncode == 1, f"submit_feedback.py must refuse (exit 1); got {submit.returncode}:\n{submit.stderr}"
    assert submit.stdout == "", f"nothing on stdout on a refusal, got {submit.stdout!r}"
    assert any(line.startswith("submit-failed:destination-unwritable:") for line in h.stderr_lines(submit)), (
        f"the destination-unwritable reason line is missing:\n{submit.stderr}")
    assert any("destination could not be written" in line for line in h.refusal_lines(submit)), submit.stderr
    for declaration in declarations:
        assert str(declaration) in submit.stderr, (
            f"the refusal must name every declaration path it checked, but {declaration} is missing:\n"
            f"{submit.stderr}")

    emit = _run_emit(project, tmpdir)
    assert emit.returncode == 0, f"emit_event.py must exit 0 and drop the event: {emit.stderr}"
    assert "WARNING" in emit.stderr, f"emit_event.py must warn on stderr:\n{emit.stderr}"

    guard = _run_guard(project, tmpdir, "warn")
    assert guard.returncode == 0, f"the guard must block no tool call because of it: {guard.returncode}"
    assert "inline_work_guard: WARNING:" in guard.stderr, f"the guard must warn:\n{guard.stderr}"

    after = h.snapshot(project) - {str(project / ".build-feature.lock")}
    assert after == before, f"nothing may be created under P, but found: {sorted(after - before)}"


def test_copied_writers_refuse_when_no_or_several_installs_hold_a_declaration(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: failure
    """No candidate declaration, then (in a second project) two sibling output roots that both hold one.
    Each copied writer refuses as it does today (submit exit 1, empty stdout, destination-unwritable line;
    emit exit 0 plus warning, no event; guard warns and does not block), and nothing appears under P or in
    either declared log root. The several-candidates case must also name every declaration path checked."""
    # Case 1: no candidate. P/config holds the categories only, so the sole refusal reason is the sink.
    first = tmp_path / "none"
    first.mkdir()
    project, out_root, log_root, tmpdir = _copied_project(first, declare_root=False)
    (project / "config").mkdir()
    shutil.copy2(out_root / "config" / _CATEGORIES, project / "config" / _CATEGORIES)
    assert not list(project.glob("*/config/knowledge_sink.json")), "fixture: no candidate declaration"
    before = h.snapshot(project)
    _assert_refused(project, tmpdir, before, [])
    assert not log_root.exists(), "no writer may create the declared log root when there is no declaration"

    # Case 2: two sibling output roots, each with its own declaration and distinct log root.
    second = tmp_path / "several"
    second.mkdir()
    project, out_root, log_root, tmpdir = _copied_project(second)
    other = project / ".other"
    (other / "config").mkdir(parents=True)
    other_log_root = second / "other_enduring" / "debugging" / "logs"
    other_log_root.parent.parent.mkdir()
    h.declare(other, other_log_root)
    (project / "config").mkdir()
    shutil.copy2(out_root / "config" / _CATEGORIES, project / "config" / _CATEGORIES)
    declarations = [h.declaration_path(out_root), h.declaration_path(other)]
    assert all(path.is_file() for path in declarations), "fixture: two candidate declarations"
    before = h.snapshot(project)
    _assert_refused(project, tmpdir, before, declarations)
    assert not log_root.exists() and not other_log_root.exists(), (
        "picking one of several candidates would create its log root; neither may exist")


def _assert_submit_refused_for_the_destination(project: Path, tmpdir: Path, declarations: list[Path]) -> None:
    submit = _run_submit(project, tmpdir)
    assert submit.returncode == 1, f"submit_feedback.py must refuse (exit 1); got {submit.returncode}:\n{submit.stderr}"
    assert submit.stdout == "", f"nothing on stdout on a refusal, got {submit.stdout!r}"
    reasons = [line for line in h.stderr_lines(submit) if line.startswith(h.REASON_LINE_PREFIX)]
    assert len(reasons) == 1 and reasons[0].startswith("submit-failed:destination-unwritable:"), (
        f"the refusal must be for the destination, not for the categories file; reason lines {reasons}:\n"
        f"{submit.stderr}")
    for declaration in declarations:
        assert str(declaration) in submit.stderr, (
            f"the refusal must name every declaration path it checked, but {declaration} is missing:\n"
            f"{submit.stderr}")


def test_copied_submit_feedback_without_project_config_refuses_for_the_destination(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: failure
    """Consumer shape: P has no config/ directory at all. With a copied scripts/feedback and (a) no candidate
    declaration, (b) two sibling output roots that both hold one, the copy must refuse for the DESTINATION
    (exit 1, empty stdout, destination-unwritable reason line), and in (b) name both declaration paths. Must
    catch loading feedback_categories.yaml from P/config before the sink refusal, which refuses with
    facility-unavailable (the categories) instead."""
    first = tmp_path / "none"
    first.mkdir()
    project, _out_root, _log_root, tmpdir = _copied_project(first, declare_root=False)
    assert not (project / "config").exists(), "fixture: P has no config directory"
    assert not list(project.glob("*/config/knowledge_sink.json")), "fixture: no candidate declaration"
    before = h.snapshot(project)
    _assert_submit_refused_for_the_destination(project, tmpdir, [])
    assert h.snapshot(project) == before, "nothing may be created under P"

    second = tmp_path / "several"
    second.mkdir()
    project, out_root, _log_root, tmpdir = _copied_project(second)
    other = project / ".other"
    (other / "config").mkdir(parents=True)
    other_log_root = second / "other_enduring" / "debugging" / "logs"
    other_log_root.parent.parent.mkdir()
    h.declare(other, other_log_root)
    assert not (project / "config").exists(), "fixture: P has no config directory"
    declarations = [h.declaration_path(out_root), h.declaration_path(other)]
    assert all(path.is_file() for path in declarations), "fixture: two candidate declarations"
    before = h.snapshot(project)
    _assert_submit_refused_for_the_destination(project, tmpdir, declarations)
    assert h.snapshot(project) == before, "nothing may be created under P"


@pytest.mark.shared_layout_reader
def test_gemini_copies_find_the_declaration(shared_reference_layout, tmp_path):
    # covers: INF-500d-4-xiii
    # angle: boundary
    """P/.gemini is an ordinary-directory copy of O/gemini, which is the REAL deployed gemini tree of the shared
    reference layout. The copied emit_event.py and guard, run from there, must land under R and create nothing
    under P. A wrong parents[N] for the .gemini location (one directory too high or too low) cannot reach P."""
    real_gemini = Path(shared_reference_layout) / ".leafcutter" / "gemini"
    emit_rel = Path("skills") / "agent-telemetry" / "scripts" / "emit_event.py"
    guard_rel = Path("hooks") / "inline_work_guard.py"
    assert (real_gemini / emit_rel).is_file(), f"the deployed install has no gemini {emit_rel}"
    assert (real_gemini / guard_rel).is_file(), f"the deployed install has no gemini {guard_rel}"

    project, out_root, log_root, tmpdir = _copied_project(tmp_path)
    shutil.copytree(real_gemini, out_root / "gemini", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(out_root / "gemini", project / ".gemini", symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    gemini = project / ".gemini"
    assert gemini.is_dir() and not gemini.is_symlink(), "fixture: P/.gemini must be an ordinary directory"
    declared = h.read_declaration(out_root)
    before = h.snapshot(project)

    emit = h.run_py(gemini / emit_rel, h.emit_args(), project, tmpdir)
    assert emit.returncode == 0, emit.stderr
    stream = Path(declared["operational_telemetry_stream"])
    assert stream.is_file(), f"no event in the declared telemetry stream {stream}; emit stderr:\n{emit.stderr}"
    events = h.read_records(stream)
    assert len(events) == 1 and events[0]["event_type"] == "agent_start", events

    (project / ".build-feature.lock").write_text("locked\n", encoding="utf-8")
    guard = h.run_py(gemini / guard_rel, [], project, tmpdir, stdin=_guard_payload(project))
    assert guard.returncode == 2, f"block mode must still block (exit 2); got {guard.returncode}: {guard.stderr}"
    audit = log_root / _AUDIT_NAME
    assert audit.is_file(), f"no audit record under the log root {log_root}; guard stderr:\n{guard.stderr}"
    records = h.read_records(audit)
    assert len(records) == 1 and records[0]["tool_name"] == "Write", records

    new_under_project = sorted(h.snapshot(project) - before - {str(project / ".build-feature.lock")})
    assert not new_under_project, f"nothing may be created under P, but found: {new_under_project}"


def _linked_project(base: Path) -> tuple[Path, Path, Path, Path, Path, Path]:
    """The ordinary LINKED layout: P with O's .claude links, plus P/scripts/feedback linked into O.

    O's declaration is removed and P/.other declares a different log root R2 (its holder exists, so the
    declaration is usable and a wrong writer would really write there). Returns
    (P, O, R, R2, other, tmpdir); R is where O's declaration points once it is restored.
    """
    base.mkdir(exist_ok=True)
    tmpdir = base / "tmpdir"
    tmpdir.mkdir()
    holder = base / "enduring"
    holder.mkdir()
    log_root = holder / "debugging" / "logs"
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    h.declare(out_root, log_root)
    h.declaration_path(out_root).unlink()
    (project / "scripts").mkdir()
    (project / "scripts" / "feedback").symlink_to("../.leafcutter/scripts/feedback")
    other = project / ".other"
    (other / "config").mkdir(parents=True)
    other_log_root = base / "other_enduring" / "debugging" / "logs"
    other_log_root.parent.parent.mkdir()
    h.declare(other, other_log_root)
    assert (project / "scripts" / "feedback").is_symlink() and (project / ".claude" / "hooks").is_symlink()
    assert not h.declaration_path(out_root).exists() and h.declaration_path(other).is_file()
    return project, out_root, log_root, other_log_root, other, tmpdir


def _linked_routes(project: Path, out_root: Path) -> dict[str, tuple[Path, Path, Path]]:
    """Per route: (submit, emit, guard) script paths, reached through the links and directly from O."""
    emit_rel = Path("skills") / "agent-telemetry" / "scripts" / "emit_event.py"
    return {
        "through the links": (project / "scripts" / "feedback" / "submit_feedback.py",
                              project / ".claude" / emit_rel, project / ".claude" / "hooks" / "inline_work_guard.py"),
        "directly from O": (out_root / "scripts" / "feedback" / "submit_feedback.py",
                            out_root / emit_rel, out_root / "hooks" / "inline_work_guard.py"),
    }


def _run_guard_script(script: Path, project: Path, tmpdir: Path):
    (project / ".build-feature.lock").write_text("locked\n", encoding="utf-8")
    return h.run_py(script, [], project, tmpdir, stdin=_guard_payload(project),
                    env_extra={"INLINE_WORK_GUARD_MODE": "warn"})


def _assert_nothing_under_r2(route: str, other_log_root: Path) -> None:
    assert not other_log_root.exists(), (
        f"{route}: a writer took another install's declaration and wrote under {other_log_root}: "
        f"{sorted(h.snapshot(other_log_root.parent.parent))}")


def _assert_gemini_link_warns(real_gemini: Path, base: Path) -> None:
    """P/.gemini is the build's link to O/gemini; O's declaration is missing; P/.other declares R2."""
    project, out_root, _log_root, other_log_root, _other, tmpdir = _linked_project(base)
    shutil.copytree(real_gemini, out_root / "gemini", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    (project / ".gemini").symlink_to(".leafcutter/gemini")
    route = "through the .gemini link at the top level"
    emit = h.run_py(project / ".gemini" / "skills" / "agent-telemetry" / "scripts" / "emit_event.py",
                    h.emit_args(), project, tmpdir)
    guard = _run_guard_script(project / ".gemini" / "hooks" / "inline_work_guard.py", project, tmpdir)
    _assert_nothing_under_r2(route, other_log_root)
    assert emit.returncode == 0 and "WARNING" in emit.stderr, f"{route}: emit_event must warn:\n{emit.stderr}"
    assert guard.returncode == 0 and "inline_work_guard: WARNING:" in guard.stderr, (
        f"{route}: the guard must warn and not block:\n{guard.stderr}")


def _assert_scripts_top_link_refuses(base: Path, *, other_is_complete: bool) -> None:
    """P/scripts is itself a link to O/scripts; O's declaration is missing; P/.other declares R2."""
    project, out_root, _log_root, other_log_root, other, tmpdir = _linked_project(base)
    (project / "scripts" / "feedback").unlink()
    (project / "scripts").rmdir()
    (project / "scripts").symlink_to(".leafcutter/scripts")
    if other_is_complete:
        shutil.copy2(out_root / "config" / _CATEGORIES, other / "config" / _CATEGORIES)
        shutil.copytree(out_root / "scripts" / "knowledge", other / "scripts" / "knowledge")
    route = f"through the P/scripts link (.other complete: {other_is_complete})"
    submit = h.run_py(project / "scripts" / "feedback" / "submit_feedback.py", h.submit_args(), project, tmpdir)
    _assert_nothing_under_r2(route, other_log_root)
    assert submit.returncode == 1 and submit.stdout == "", f"{route}: submit must refuse:\n{submit.stderr}"
    assert any(line.startswith("submit-failed:destination-unwritable:") for line in h.stderr_lines(submit)), (
        f"{route}: the destination-unwritable reason line is missing:\n{submit.stderr}")


def _assert_run_from_o_without_categories_keeps_todays_reason(base: Path) -> None:
    """From O, with neither O's declaration nor O's categories file: today's facility-unavailable line."""
    base.mkdir()
    tmpdir = base / "tmpdir"
    tmpdir.mkdir()
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    (out_root / "config" / _CATEGORIES).unlink()
    submit = h.run_py(h.submit_script(out_root), h.submit_args(), project, tmpdir)
    reasons = [line for line in h.stderr_lines(submit) if line.startswith(h.REASON_LINE_PREFIX)]
    assert submit.returncode == 1 and submit.stdout == "", submit.stderr
    assert len(reasons) == 1 and reasons[0].startswith("submit-failed:facility-unavailable:"), (
        f"a run from O is not a copy; today's reason line must be unchanged, got {reasons}:\n{submit.stderr}")


@pytest.mark.shared_layout_reader
def test_linked_writers_never_take_another_installs_declaration(shared_reference_layout, tmp_path):
    # covers: INF-500d-4-xiii
    # angle: discrimination
    """Linked layout, O's declaration removed, P/.other declaring a different log root R2. Every writer, run
    through the links and directly from O, refuses or warns and nothing exists under R2: only a COPY looks
    beyond its own install. Then O's declaration is restored and all three writers use O's, not .other's.
    Must catch searching sibling installs whenever today's declaration is absent, link or not."""
    project, out_root, log_root, other_log_root, _other, tmpdir = _linked_project(tmp_path)
    routes = _linked_routes(project, out_root)
    lock = str(project / ".build-feature.lock")
    before = h.snapshot(project) - {lock}
    r2_holder = other_log_root.parent.parent

    for route, (submit_py, emit_py, guard_py) in routes.items():
        emit = h.run_py(emit_py, h.emit_args(), project, tmpdir)
        guard = _run_guard_script(guard_py, project, tmpdir)
        submit = h.run_py(submit_py, h.submit_args(), project, tmpdir)
        assert not other_log_root.exists(), (
            f"{route}: a writer took another install's declaration and wrote under {other_log_root}: "
            f"{sorted(h.snapshot(other_log_root.parent.parent))}")
        assert emit.returncode == 0 and "WARNING" in emit.stderr, f"{route}: emit_event must warn:\n{emit.stderr}"
        assert guard.returncode == 0 and "inline_work_guard: WARNING:" in guard.stderr, (
            f"{route}: the guard must warn and not block:\n{guard.stderr}")
        assert submit.returncode == 1 and submit.stdout == "", f"{route}: submit must refuse:\n{submit.stderr}"
        assert any(line.startswith("submit-failed:destination-unwritable:") for line in h.stderr_lines(submit)), (
            f"{route}: the destination-unwritable reason line is missing:\n{submit.stderr}")
    assert h.snapshot(r2_holder) == {str(r2_holder), str(other_log_root.parent.parent)}, "nothing under R2's holder"
    assert h.snapshot(project) - {lock} == before, "nothing may be created under P"

    h.declare(out_root, log_root)
    declared = h.read_declaration(out_root)
    assert declared["operational_log_root"] == str(log_root), "fixture: O's declaration is restored"
    for route, (submit_py, emit_py, guard_py) in routes.items():
        submit = h.run_py(submit_py, h.submit_args(), project, tmpdir)
        assert submit.returncode == 0, f"{route}: submit must use O's declaration:\n{submit.stderr}"
        assert h.run_py(emit_py, h.emit_args(), project, tmpdir).returncode == 0
        assert _run_guard_script(guard_py, project, tmpdir).returncode == 0
    sink = Path(declared["feedback_sink"])
    assert len(h.read_records(sink)) == 2, f"both submits must land in O's sink {sink}"
    assert len(h.read_records(Path(declared["operational_telemetry_stream"]))) == 2, "both events under R"
    assert len(h.read_records(log_root / _AUDIT_NAME)) == 2, "both audit records under R"
    assert not other_log_root.exists(), "nothing may land in .other's log root"

    real_gemini = Path(shared_reference_layout) / ".leafcutter" / "gemini"
    _assert_gemini_link_warns(real_gemini, tmp_path / "gemini_link")
    _assert_scripts_top_link_refuses(tmp_path / "scripts_link", other_is_complete=False)
    _assert_scripts_top_link_refuses(tmp_path / "scripts_link_complete", other_is_complete=True)
    _assert_run_from_o_without_categories_keeps_todays_reason(tmp_path / "from_o")


def test_unusable_candidate_paths_are_ignored_by_every_writer(tmp_path):
    # covers: INF-500d-4-xiii
    # angle: discrimination
    """Copied layout, O declared, plus P/.stale/config/knowledge_sink.json as a dangling symlink and, in a
    second project, as a directory. All three copied writers must land at O's declared location and none may
    warn or refuse. Must catch a glob match counted as a candidate without an is_file check: two matches
    make the copy ambiguous and the writers refuse or drop the record."""
    dangling = tmp_path / "dangling"
    dangling.mkdir()
    project, out_root, log_root, tmpdir = _copied_project(dangling)
    (project / ".stale" / "config").mkdir(parents=True)
    (project / ".stale" / "config" / "knowledge_sink.json").symlink_to(dangling / "gone.json")
    _assert_all_three_land_under_log_root(project, out_root, log_root, tmpdir)

    directory = tmp_path / "directory"
    directory.mkdir()
    project, out_root, log_root, tmpdir = _copied_project(directory)
    (project / ".stale" / "config" / "knowledge_sink.json").mkdir(parents=True)
    _assert_all_three_land_under_log_root(project, out_root, log_root, tmpdir)


def _assert_project_with_own_config_skills_hooks_still_lands_under_r(base: Path) -> None:
    """(a) P has its own top-level config/ (with the categories file), skills/ and hooks/ directories."""
    project, out_root, log_root, tmpdir = _copied_project(base)
    for name in ("config", "skills", "hooks"):
        (project / name).mkdir()
    shutil.copy2(out_root / "config" / _CATEGORIES, project / "config" / _CATEGORIES)
    _assert_all_three_land_under_log_root(project, out_root, log_root, tmpdir)


def _assert_run_from_o_gemini_is_not_a_copy(real_gemini: Path, base: Path) -> None:
    """(b) emit_event and the guard run directly from O/gemini; O has no declaration; O/x declares R3."""
    base.mkdir()
    tmpdir = base / "tmpdir"
    tmpdir.mkdir()
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    shutil.copytree(real_gemini, out_root / "gemini", symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    (out_root / "x" / "config").mkdir(parents=True)
    (base / "x_enduring").mkdir()
    r3 = base / "x_enduring" / "logs"
    h.declare(out_root / "x", r3)
    assert not h.declaration_path(out_root).exists(), "fixture: O holds no declaration"
    emit = h.run_py(out_root / "gemini" / "skills" / "agent-telemetry" / "scripts" / "emit_event.py",
                    h.emit_args(), project, tmpdir)
    guard = _run_guard_script(out_root / "gemini" / "hooks" / "inline_work_guard.py", project, tmpdir)
    _assert_nothing_under_r2("directly from O/gemini", r3)
    assert emit.returncode == 0 and "WARNING" in emit.stderr, f"emit_event must warn as today:\n{emit.stderr}"
    assert guard.returncode == 0 and "inline_work_guard: WARNING:" in guard.stderr, (
        f"the guard must warn as today:\n{guard.stderr}")


@pytest.mark.shared_layout_reader
def test_project_root_with_its_own_config_skills_and_hooks_still_counts_as_a_project(
    shared_reference_layout, tmp_path,
):
    # covers: INF-500d-4-xiii
    # angle: boundary
    """(a) A copied layout whose P also has top-level config/ (with feedback_categories.yaml), skills/ and
    hooks/ directories: all three copied writers still land under R (P is not mistaken for an output root).
    (b) emit_event and the guard run directly from O/gemini with O's declaration missing and a contrived
    O/x/config/knowledge_sink.json declaring R3: both warn as today and nothing exists under R3 (a run from
    O/gemini is not a copy rooted at O)."""
    real_gemini = Path(shared_reference_layout) / ".leafcutter" / "gemini"
    (tmp_path / "a").mkdir()
    _assert_project_with_own_config_skills_hooks_still_lands_under_r(tmp_path / "a")
    _assert_run_from_o_gemini_is_not_a_copy(real_gemini, tmp_path / "b")
