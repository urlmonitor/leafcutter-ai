"""
MODULE: test_inf_500d_4_xiv_copied_readers
GOAL: Pin that the four feedback readers (aggregate, list_tags, link_feedback, resolve_feedback) read their
    install's DECLARED feedback_sink when run from an ordinary-directory COPY of scripts/feedback, as the
    workspace maker's copy build produces, and still behave as today in every linked layout.
AC: INF-500d-4-xiv (KI-FC-20261215; the readers' counterpart of INF-500d-4-xiii).

REAL-ARTIFACT NOTE: the install is the deployed layout from ``_inf_500d_4_helpers.deploy_install``; the
    declaration is written by the real build helper (``h.declare``); the feedback records are filed by the REAL
    producer (the deployed ``submit_feedback.py``). Each reader runs as a subprocess from its copy; assertions
    read the reader's output and the sink file on disk. No build.py is spawned.
"""
# @ac-tag: INF-500d-4-xiv

from __future__ import annotations

import json
import shutil
from pathlib import Path

from unit_tests.feedback import _inf_500d_4_helpers as h

_TAG = "xivprobe"
_READERS = ("aggregate.py", "list_tags.py", "link_feedback.py", "resolve_feedback.py")
_NO_DECLARATION = "no usable build-time declaration"


def _seed(out_root: Path, project: Path, tmpdir: Path, install: Path, count: int, tag: str) -> tuple[Path, list[str]]:
    """File ``count`` real reports into the feedback_sink that ``install`` declares; return (sink, ids)."""
    sink = Path(h.read_declaration(install)["feedback_sink"])
    sink.parent.mkdir(parents=True, exist_ok=True)
    ids = h.seed_reports(out_root, project, tmpdir, sink, count, tag=tag)
    assert sink.is_file() and len(h.read_records(sink)) == count, f"fixture: {count} records in {sink}"
    return sink, ids


def _copied_project(base: Path, *, out_name: str = ".leafcutter", declare_root: bool = True):
    """P with scripts/feedback as an ORDINARY COPY of O/scripts/feedback; returns (P, O, sink, ids, tmpdir)."""
    tmpdir = base / "tmpdir"
    tmpdir.mkdir()
    log_root = base / "enduring" / "debugging" / "logs"
    (base / "enduring").mkdir()
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    if out_name != ".leafcutter":
        renamed = project / out_name
        out_root.rename(renamed)
        out_root = renamed
    sink: Path | None = None
    ids: list[str] = []
    if declare_root:
        h.declare(out_root, log_root)
        sink, ids = _seed(out_root, project, tmpdir, out_root, 2, _TAG)
    (project / "scripts").mkdir(exist_ok=True)
    shutil.copytree(out_root / "scripts" / "feedback", project / "scripts" / "feedback",
                    ignore=shutil.ignore_patterns("__pycache__"))
    copied = project / "scripts" / "feedback"
    assert copied.is_dir() and not copied.is_symlink(), "fixture: an ordinary directory"
    assert not (project / "config" / "knowledge_sink.json").exists(), "fixture: P/config holds no declaration"
    return project, out_root, sink, ids, tmpdir


def _run(reader_dir: Path, name: str, args: list[str], project: Path, tmpdir: Path):
    return h.run_py(reader_dir / name, args, project, tmpdir)


def _assert_reads_the_sink(reader_dir: Path, project: Path, tmpdir: Path, sink: Path, ids: list[str]) -> None:
    agg = _run(reader_dir, "aggregate.py", ["--json"], project, tmpdir)
    assert agg.returncode == 0, f"aggregate.py must read the declared sink; exit {agg.returncode}:\n{agg.stderr}"
    assert sorted(rec["feedback_id"] for rec in json.loads(agg.stdout)) == sorted(ids), agg.stdout
    assert f"read 2 records from {sink.resolve()}" in agg.stderr, agg.stderr
    tags = _run(reader_dir, "list_tags.py", [], project, tmpdir)
    assert tags.returncode == 0, f"list_tags.py must read the declared sink; exit {tags.returncode}:\n{tags.stderr}"
    assert _TAG in tags.stdout, f"list_tags.py must list the seeded tag {_TAG!r}:\n{tags.stdout}"
    assert f"read 2 records from {sink.resolve()}" in tags.stderr, tags.stderr


def test_copied_readers_read_the_declared_sink(tmp_path):
    # covers: INF-500d-4-xiv
    # angle: real_artifact
    """P/scripts/feedback is an ordinary copy; P/config holds no declaration. Run all four readers from the
    copy with no input path: aggregate and list_tags report the two seeded records read from the declared
    sink under R, link_feedback and resolve_feedback change the record in that sink, nothing is created
    under P. Fails today: the copy resolves its root to P and refuses for a missing declaration."""
    project, _out, sink, ids, tmpdir = _copied_project(tmp_path)
    copy = project / "scripts" / "feedback"
    before = h.snapshot(project)

    _assert_reads_the_sink(copy, project, tmpdir, sink, ids)

    link = _run(copy, "link_feedback.py", ["--feedback-id", ids[0], "--pr", "4242"], project, tmpdir)
    assert link.returncode == 0, f"link_feedback.py must change the declared sink; exit {link.returncode}:\n{link.stderr}"
    records = {rec["feedback_id"]: rec for rec in h.read_records(sink)}
    assert "4242" in json.dumps(records[ids[0]]), f"the link must land in the declared sink: {records[ids[0]]}"
    assert "4242" not in json.dumps(records[ids[1]]), "only the named record changes"

    res = _run(copy, "resolve_feedback.py", ["--feedback-id", ids[1], "--note", "xiv"], project, tmpdir)
    assert res.returncode == 0, f"resolve_feedback.py must change the declared sink; exit {res.returncode}:\n{res.stderr}"
    records = {rec["feedback_id"]: rec for rec in h.read_records(sink)}
    assert records[ids[1]].get("resolved_at"), f"the record in the declared sink must be resolved: {records[ids[1]]}"
    assert not records[ids[0]].get("resolved_at"), "only the named record is resolved"
    assert h.snapshot(project) == before, f"nothing may be created under P: {sorted(h.snapshot(project) - before)}"


def test_copied_readers_find_an_output_root_not_named_leafcutter(tmp_path):
    # covers: INF-500d-4-xiv
    # angle: boundary
    """Same copied layout with O renamed to P/.tools: a read must still find the declared sink. A fix that
    hardcodes ``.leafcutter`` cannot find P/.tools/config/knowledge_sink.json."""
    project, out_root, sink, ids, tmpdir = _copied_project(tmp_path, out_name=".tools")
    assert out_root.name == ".tools" and not (project / ".leafcutter").exists(), "fixture: renamed output root"

    _assert_reads_the_sink(project / "scripts" / "feedback", project, tmpdir, sink, ids)


def _assert_all_readers_refuse(copy: Path, project: Path, tmpdir: Path, declarations: list[Path]) -> None:
    ids = ["fb_2026-01-01_00000000"]
    cases = {
        "aggregate.py": [], "list_tags.py": [],
        "link_feedback.py": ["--feedback-id", ids[0], "--pr", "1"],
        "resolve_feedback.py": ["--feedback-id", ids[0]],
    }
    for name, args in cases.items():
        proc = _run(copy, name, args, project, tmpdir)
        assert proc.returncode != 0, f"{name} must refuse; got exit 0:\n{proc.stdout}"
        assert _NO_DECLARATION in proc.stderr, f"{name}: today's refusal text is missing:\n{proc.stderr}"
        for declaration in declarations:
            assert str(declaration) in proc.stderr, (
                f"{name}: the refusal must name every declaration path it checked; {declaration} is missing:\n"
                f"{proc.stderr}")


def test_copied_readers_refuse_when_no_or_several_installs_hold_a_declaration(tmp_path):
    # covers: INF-500d-4-xiv
    # angle: failure
    """No candidate declaration, then (second project) two installs under P that both declare a sink. Every
    reader run from the copy exits non-zero with the refusal text, names every checked declaration path, and
    the sinks are unchanged. Must catch picking one of several candidates."""
    none_base = tmp_path / "none"
    none_base.mkdir()
    project, _out, _sink, _ids, tmpdir = _copied_project(none_base, declare_root=False)
    before = h.snapshot(project)
    _assert_all_readers_refuse(project / "scripts" / "feedback", project, tmpdir, [])
    assert h.snapshot(project) == before, "nothing may be created under P"

    several = tmp_path / "several"
    several.mkdir()
    project, out_root, sink, _ids, tmpdir = _copied_project(several)
    other = project / ".other"
    (other / "config").mkdir(parents=True)
    other_log_root = several / "other_enduring" / "debugging" / "logs"
    (several / "other_enduring").mkdir()
    h.declare(other, other_log_root)
    other_sink, _other_ids = _seed(out_root, project, tmpdir, other, 2, "othertag")
    digests = {path: h.sha256(path) for path in (sink, other_sink)}
    declarations = [h.declaration_path(out_root), h.declaration_path(other)]
    before = h.snapshot(project)

    _assert_all_readers_refuse(project / "scripts" / "feedback", project, tmpdir, declarations)

    assert {path: h.sha256(path) for path in digests} == digests, "no sink may change on a refusal"
    assert h.snapshot(project) == before, "nothing may be created under P"


def _linked_layout(base: Path, *, link_scripts_dir: bool):
    """P with scripts/feedback (or scripts) LINKED into O; O's declaration removed; P/.other declares a sink
    holding records. Returns (P, O, other_sink, other_ids, tmpdir)."""
    base.mkdir()
    tmpdir = base / "tmpdir"
    tmpdir.mkdir()
    project = base / "project"
    project.mkdir()
    out_root = h.deploy_install(project)
    h.declare(out_root, base / "enduring" / "debugging" / "logs")
    (base / "enduring").mkdir()
    other = project / ".other"
    (other / "config").mkdir(parents=True)
    (base / "other_enduring").mkdir()
    h.declare(other, base / "other_enduring" / "debugging" / "logs")
    other_sink, other_ids = _seed(out_root, project, tmpdir, other, 2, "othertag")
    h.declaration_path(out_root).unlink()
    if link_scripts_dir:
        (project / "scripts").symlink_to(".leafcutter/scripts")
    else:
        (project / "scripts").mkdir()
        (project / "scripts" / "feedback").symlink_to("../.leafcutter/scripts/feedback")
    assert not h.declaration_path(out_root).exists() and h.declaration_path(other).is_file()
    return project, out_root, other_sink, other_ids, tmpdir


def test_linked_readers_never_take_another_installs_declaration(tmp_path):
    # covers: INF-500d-4-xiv
    # angle: discrimination
    """Linked layout (P/scripts/feedback a link into O, and separately P/scripts a link to O/scripts), O's
    declaration removed, P/.other declaring a different sink with records. Each reader, run through the link
    and directly from O, refuses as today and the .other sink is neither read nor changed. Must catch
    searching sibling installs from a link or from O. (May pass before the fix: it guards over-broad fixes.)"""
    for label, link_scripts_dir in (("feedback link", False), ("scripts link", True)):
        project, out_root, other_sink, other_ids, tmpdir = _linked_layout(tmp_path / label.replace(" ", "_"),
                                                                           link_scripts_dir=link_scripts_dir)
        digest = h.sha256(other_sink)
        before = h.snapshot(project)
        routes = {"through the link": project / "scripts" / "feedback", "directly from O": out_root / "scripts" / "feedback"}
        for route, reader_dir in routes.items():
            cases = {
                "aggregate.py": ["--json"], "list_tags.py": [],
                "link_feedback.py": ["--feedback-id", other_ids[0], "--pr", "77"],
                "resolve_feedback.py": ["--feedback-id", other_ids[0]],
            }
            for name, args in cases.items():
                proc = _run(reader_dir, name, args, project, tmpdir)
                where = f"{label}, {route}, {name}"
                assert proc.returncode != 0, f"{where}: must refuse as today:\n{proc.stdout}"
                assert _NO_DECLARATION in proc.stderr, f"{where}: today's refusal text is missing:\n{proc.stderr}"
                assert other_ids[0] not in proc.stdout, f"{where}: read the other install's sink"
                assert str(h.declaration_path(out_root)) in proc.stderr, f"{where}: names O's declaration:\n{proc.stderr}"
        assert h.sha256(other_sink) == digest, f"{label}: the .other sink must not change"
        assert h.snapshot(project) == before, f"{label}: nothing may be created under P"
