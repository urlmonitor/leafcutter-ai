"""
MODULE: leafcutter/scripts/feedback/feedback_sink.py
GOAL: Decide where ``submit_feedback.py`` writes when no ``--jsonl`` is given:
      the ``feedback_sink`` the install's build-time declaration records, or a
      one-line refusal that names the declaration and the failed condition.
BUSINESS CONTEXT: AC INF-500d-4-i / INF-500d-4-iv (ADR-069). A per-drive
      worktree is deleted when the drive ends, so a sink derived from where the
      script or the caller happens to stand loses the report with it
      (KI-FC-001). The only enduring answer is the absolute location the build
      recorded, and when that cannot be read the writer must say so rather than
      write somewhere disposable.
ARCHITECTURE: Sibling of ``submit_feedback.py`` (the build deploys
      ``templates/scripts/feedback/`` whole, so no deploy-map entry is needed).
      It reads the declaration through ``scripts/knowledge/sink_resolution.py``
      (``read_absolute_values``) rather than parsing the file a second time. It
      only inspects the filesystem; creating the log directory is the
      caller's job (only under a live enduring root), so a refusal creates
      nothing. "Is the enduring root gone?" is answered by
      ``sink_resolution.enduring_root_exists``, the harvester's own rule. No git, no working-directory
      lookup, no walk for ``.claude/``.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

_STREAM_KEYS = ("feedback_sink", "operational_telemetry_stream")
_REBUILD = "python scripts/build.py --target-dir <project-root>"


def declaration_path(output_root: Path) -> Path:
    """Return the build-time declaration file this install must carry."""
    return output_root / "config" / "knowledge_sink.json"


def _load_sink_resolution(output_root: Path):
    """Load the shared declaration reader that lives beside this package, or None."""
    module_path = output_root / "scripts" / "knowledge" / "sink_resolution.py"
    spec = importlib.util.spec_from_file_location("sink_resolution", module_path)
    if spec is None or spec.loader is None or not module_path.is_file():
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(reader, output_root: Path, keys: tuple[str, ...]) -> tuple[dict[str, str] | None, str | None]:
    """Read *keys* through *reader*; a stream key must satisfy ``read_usable_stream`` (ADR-069 section 4)."""
    values: dict[str, str] = {}
    for key in keys:
        if key in _STREAM_KEYS:
            stream, why = reader.read_usable_stream(output_root, key)
            if stream is None:
                return None, why
            values[key] = str(stream)
            continue
        found, condition = reader.read_absolute_values(output_root, (key,))
        if found is None:
            return None, condition
        values.update(found)
    return values, None


def read_declared(output_root: Path, keys: tuple[str, ...]) -> tuple[dict[str, str] | None, str | None]:
    """Return ``({key: absolute path}, None)`` or ``(None, condition)`` for *keys* of the declaration.

    ``feedback_sink`` and ``operational_telemetry_stream`` are streams and are
    returned only when the declaration also records an absolute
    ``operational_log_root`` with the stream directly under it -- the one
    usable-stream rule, shared with ``sink_resolution.read_usable_stream``.
    """
    reader = _load_sink_resolution(output_root)
    if reader is None:
        return None, "unreadable: the shared declaration reader scripts/knowledge/sink_resolution.py is not deployed"
    return _read(reader, output_root, keys)


def _failure(output_root: Path) -> tuple[Path | None, str | None]:
    """Return ``(sink, None)`` for a usable declaration, else ``(None, condition)``.

    "Is the enduring root gone?" is asked of ``sink_resolution.enduring_root_exists`` itself, so the
    harvester and this writer agree on every layout. A log directory (or ``debugging``) that was
    simply never created under a live project is a first write, not staleness.
    """
    reader = _load_sink_resolution(output_root)
    if reader is None:
        return None, "unreadable: the shared declaration reader scripts/knowledge/sink_resolution.py is not deployed"
    values, condition = _read(reader, output_root, ("feedback_sink",))
    if values is None:
        return None, condition
    sink = Path(values["feedback_sink"])
    if not reader.enduring_root_exists(output_root):
        return None, (
            f"stale: {reader.enduring_holder(sink.parent)} (the enduring root that should hold {sink.parent}) "
            "no longer exists, so the project was moved or deleted after the build recorded it"
        )
    return sink, None


def installs_under(project_root: Path) -> list[Path]:
    """Return every output root directly under *project_root* that holds a declaration, sorted.

    The output root's name is never assumed (AC INF-500d-4-xiii): any directory
    ``<project_root>/<name>/config/knowledge_sink.json`` counts. Only inspects the
    filesystem. ``emit_event.py`` and ``inline_work_guard.py`` carry an inline copy
    of this rule (standard library only); the feedback readers (INF-500d-4-v) may
    adopt this function later.
    """
    return sorted(path.parent.parent for path in project_root.glob("*/config/knowledge_sink.json") if path.is_file())


def is_copy(script: str, project_root: Path) -> bool:
    """Return True when *script* runs from an ordinary-directory copy of an install.

    The path is taken as invoked (``os.path.abspath``, no link followed). It is a
    copy only when (a) *project_root* is not itself an output root (it does not
    hold both ``hooks/inline_work_guard.py`` and
    ``skills/agent-telemetry/scripts/emit_event.py`` as regular files: only an
    install holds them, a project root that ships its own ``config/``, ``skills/``
    and ``hooks/`` does not), (b) the top-level directory under it that holds the
    script (``scripts``, ``.claude``, ``.gemini``) has no ``config/`` directory, and
    (c) no link lies anywhere between *project_root* and the script, the top-level
    directory included (a link into an install counts as the install). Inspects the
    filesystem only. ``emit_event.py`` and ``inline_work_guard.py`` repeat this test inline.
    """
    if (project_root / "hooks" / "inline_work_guard.py").is_file() and (
        project_root / "skills" / "agent-telemetry" / "scripts" / "emit_event.py"
    ).is_file():
        return False
    invoked = Path(os.path.abspath(script))
    parts = invoked.relative_to(project_root).parts
    if (project_root / parts[0] / "config").is_dir():
        return False
    return os.path.realpath(invoked) == os.path.join(os.path.realpath(project_root), *parts)


def config_dir_for(config_dir: Path, copy_root: Path | None) -> Path:
    """Return the config directory of the install this script belongs to.

    Only a copy (*copy_root* is the project root, else None) looks beyond its own
    place: when *config_dir* holds no declaration and exactly one directory under
    *copy_root* does, that install's ``config/`` is returned (AC INF-500d-4-xiii).
    Zero or several candidates leave *config_dir* unchanged, so the writer refuses.
    """
    if copy_root is None or declaration_path(config_dir.parent).is_file():
        return config_dir
    found = installs_under(copy_root)
    return found[0] / "config" if len(found) == 1 else config_dir


def reader_root(script: str) -> tuple[Path, Path | None]:
    """Return ``(output_root, copy_root)`` for a feedback reader at ``<root>/scripts/feedback/<name>.py``.

    Today the output root is the resolved script's ``parents[2]``. Only a COPY
    (:func:`is_copy`) looks further, exactly as ``submit_feedback.py`` does
    (:func:`config_dir_for`): the one install under the project that holds a
    declaration. *copy_root* is the project root for a copy, else ``None``; the
    reader hands it to ``feedback_reader.resolve`` so a refusal can name every
    declaration checked (AC INF-500d-4-xiv).
    """
    project = Path(os.path.abspath(script)).parents[2]
    copy_root = project if is_copy(script, project) else None
    resolved = Path(script).resolve().parents[2]
    return config_dir_for(resolved / "config", copy_root).parent, copy_root


def _ambiguous_refusal(output_root: Path, project_root: Path | None) -> tuple[str, str] | None:
    """Return ``(checked paths, condition)`` when several installs compete for a copy, else None.

    The condition ends with the advice for ambiguity: remove or rename the extra declarations.

    The checked paths name this copy's own place first, then every candidate.
    """
    if project_root is None or declaration_path(output_root).is_file():
        return None
    found = installs_under(project_root)
    if len(found) < 2:
        return None
    paths = ", ".join(str(declaration_path(root)) for root in [output_root, *found])
    return f"any of {paths}", f"ambiguous: {len(found)} installs under {project_root} each hold one"


def ambiguity(output_root: Path, copy_root: Path | None) -> tuple[str, str, str] | None:
    """Return ``(checked paths, condition, advice)`` for a copy with several competing installs, else None."""
    refusal = _ambiguous_refusal(output_root, copy_root)
    return None if refusal is None else (refusal[0], refusal[1], _advice(True))


def _advice(ambiguous: bool) -> str:
    """Return the closing advice: rebuild normally, remove or rename the extra declarations when ambiguous."""
    if ambiguous:
        return (
            "Remove or rename the extra <name>/config/knowledge_sink.json files under the project "
            "so that exactly one install declares itself."
        )
    return f"Rebuild ({_REBUILD}) to re-declare it at this install's current location."


def resolve_feedback_sink(output_root: Path, project_root: Path | None = None) -> tuple[Path | None, str | None]:
    """Resolve the declared sink, or the one-line refusal to print instead.

    Returns ``(sink, None)`` when the declaration is usable, else ``(None,
    message)`` where *message* is a single line naming the expected declaration
    and the condition that failed (absent, unreadable, unparseable, missing,
    not absolute, stale). The refusal is the "destination could not be written"
    reason of INF-500d-3: nothing was written, so it must never read as a
    written-but-uncited record. When *project_root* is given and several installs
    under it hold a declaration (INF-500d-4-xiii), the message names every one of
    them. Creates nothing.
    """
    ambiguous = _ambiguous_refusal(output_root, project_root)
    expected, condition = ambiguous if ambiguous else (str(declaration_path(output_root)), None)
    if ambiguous is None:
        sink, condition = _failure(output_root)
        if sink is not None:
            return sink, None
    message = (
        "[submit_feedback] ERROR: destination could not be written: the durable feedback "
        f"location cannot be determined from the build-time declaration {expected} "
        f"({condition}). Refusing to fall back to the working directory or the script location; "
        f"nothing was recorded. {_advice(ambiguous is not None)}"
    )
    return None, " ".join(message.split())


# DECISION HISTORY
# ================================================================================
# - 2026-12-15 15:00 [python-coder]: Added reader_root / ambiguity for the feedback readers (AC INF-500d-4-xiv): reader_root gives a reader its output root by the same copy rule submit_feedback uses (is_copy, config_dir_for), ambiguity gives feedback_reader the several-installs refusal parts (every checked path, condition, advice) from _ambiguous_refusal, so there is no second copy rule.
# - 2026-12-15 12:00 [python-coder]: Added installs_under / is_copy / config_dir_for so a copied install (an ordinary directory, not a link into the output root) finds its declaration: today's place first, then the single sibling output root under the project, refusing on zero or several and naming every checked path (this copy's own place and each candidate; no failure check is run against the project for the ambiguous case); the output root's name is never assumed. Only a COPY looks: is_copy is false for a project root that is itself an output root (it holds hooks/inline_work_guard.py and skills/agent-telemetry/scripts/emit_event.py as regular files, which only an install holds; the same test is repeated inline in emit_event.py and inline_work_guard.py), for a top-level directory holding config/, and whenever any link lies between the project root and the script (the top-level directory included, compared against realpath(project)), so a link into an install, or a run from the install, never takes a sibling install's declaration. The feedback readers (INF-500d-4-v) can adopt these helpers later. (AC INF-500d-4-xiii)
