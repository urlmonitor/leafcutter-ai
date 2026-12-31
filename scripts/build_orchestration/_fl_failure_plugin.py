"""
MODULE: scripts/build_orchestration/_fl_failure_plugin.py
GOAL: The pytest plugin that writes down what each failing test failed with
    (criterion BO-2400a-4-v).
BUSINESS CONTEXT: The red and the green check of the fast lane name what a test
    failed with and recognise the same failure in another run.
ARCHITECTURE: _fl_failure_text copies this one file under a unique name into a
    temp folder and hands the copy to the pytest child, so it imports the
    standard library only. Imported under that name it puts PYTEST_ADDOPTS,
    PYTHONPATH and sys.path back at once, before any conftest is loaded, and
    only where they still hold what the decorator put there;
    pytest_exception_interact appends one JSON line per failure. Imported under
    its own name it does nothing. A signature is the test line, a hash of the
    whole error text and its first line. In the first line every path is masked,
    for the reader; the hash masks only the folders and addresses of the run, so
    a changed value anywhere in the text gives another signature.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

# BO-2400a-4-v
PREFIX = "fl_ft_"  # module name of the plugin copy; only that copy activates
FILE_ENV = "FL_FAILURE_TEXT_FILE"
SAVED_ENV = "FL_FAILURE_TEXT_SAVED"
_ADDR = re.compile(r"0x[0-9a-fA-F]+")
_KNOWN = "<known>"  # stands for a folder that differs between runs or machines
_TAIL = r"""[^\s'\"<>()\[\],;]*"""
_START = r"(?:[A-Za-z]:[\\/]|\\\\[\w.$-]+\\|/)"
# A quoted path may hold spaces; the quotes say where it ends.
_QUOTED_PATH = re.compile(r"""(?<!\w)(['"])((?:<known>|""" + _START + r""")(?:(?!\1).)*)\1""")
_PATH = re.compile(r"(?<![\w.])" + _START + _TAIL)
_KNOWN_PATH = re.compile(_KNOWN + _TAIL)
_ENVIRON = re.compile(r"environ\(\{(?:.*\}\)|.*)")
_SCRATCH = "<scratch>"
_OBJECT_AT = re.compile(r"\bat 0x[0-9a-fA-F]+")  # an address in a repr, not a hex value
#: The random names tempfile makes directly in the scratch folder, with or without a prefix.
_TEMP_NAME = re.compile(
    r"(<scratch>[\\/]+(?:[\w-]*[_-])?)"
    r"(?:tmp[a-z0-9_]{8}|(?=[a-z_]*[0-9])(?=[0-9_]*[a-z])[a-z0-9_]{8})(?![\w-])")
#: About one such name in twelve holds no digit. After a prefix ending in "-" any 8 characters
#: count as random, unless a file ending such as ".json" follows (a file somebody named).
_DASHED_NAME = re.compile(r"(<scratch>[\\/]+[\w-]*-)[a-z0-9_]{8}(?![\w-]|\.\w)")
_state: dict = {"file": None}


def put_env(name: str, value: str | None) -> None:
    """Set environment variable *name*, or remove it when *value* is None."""
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def same_file(path: str) -> str:
    """*path* in the one spelling two processes agree on."""
    return os.path.normcase(os.path.abspath(path))


def _restore_addopts(token: str, set_value: str, before: str | None) -> None:
    """Take the plugin out of PYTEST_ADDOPTS; keep what someone else wrote meanwhile."""
    current = os.environ.get("PYTEST_ADDOPTS")
    if current == set_value:
        put_env("PYTEST_ADDOPTS", before)
    elif current and token in current:
        os.environ["PYTEST_ADDOPTS"] = current.replace(token, "").strip()


def _remove_search_path(own: str, before: str | None) -> None:
    """Take the plugin folder out of PYTHONPATH and sys.path; keep everything else."""
    sys.path[:] = [p for p in sys.path if same_file(p or ".") != own]
    parts = os.environ.get("PYTHONPATH", "").split(os.pathsep)
    kept = [p for p in parts if not p or same_file(p) != own]
    if len(kept) == len(parts):
        return
    joined = os.pathsep.join(kept)
    put_env("PYTHONPATH", joined if joined or before is not None else None)


def _activate() -> None:
    """In the pytest child: remember the failure file, take the plugin out of the environment."""
    target = os.environ.pop(FILE_ENV, None)
    if target is None:
        return
    _state["file"] = target
    saved = json.loads(os.environ.pop(SAVED_ENV))
    _restore_addopts(f"-p {__name__}", saved["set"], saved["addopts"])
    _remove_search_path(same_file(os.path.dirname(__file__)), saved["path"])


def _project_root(test_file: Path, rootdir: Path) -> Path:
    """The repository of the test, else pytest's rootdir.

    The green check starts pytest in the folder of the tests when no pytest settings file
    exists, the red check in the folder it was called in, so their rootdirs differ.
    """
    return next((p for p in test_file.parents if (p / ".git").exists()), rootdir)


def _project_folders(root: Path, config) -> list[tuple[str, str]]:
    """Each folder whose name differs between runs or machines with its token, longest first."""
    factory = getattr(config, "_tmp_path_factory", None)
    basetemp = getattr(factory, "_basetemp", None) or config.getoption("basetemp", None)
    scratch = tempfile.gettempdir()
    found = [(scratch, _SCRATCH), (os.path.expanduser("~"), "<home>"), (str(root), "<project>")]
    if basetemp:
        found.append((str(basetemp), "<basetemp>"))
    try:
        found.append((os.path.join(scratch, f"pytest-of-{getpass.getuser()}"), _SCRATCH))
    except (OSError, KeyError, ImportError) as exc:
        print(f"[fl-failure-text] no user name to mask: {exc}", file=sys.stderr)
    found += [(os.path.realpath(folder), token) for folder, token in found]
    kept = {folder: token for folder, token in found if len(folder) > 3}
    return sorted(kept.items(), key=lambda item: len(item[0]), reverse=True)


def _hide_folders(text: str, folders: list[tuple[str, str]]) -> str:
    """Write the token of each folder where a path starts with it."""
    flags = re.IGNORECASE if os.name == "nt" else 0
    for folder, token in folders:  # literally: these may hold spaces
        for form in (folder.replace("\\", "\\\\"), folder, folder.replace("\\", "/")):
            pattern = r"(?<![\w.-])" + re.escape(form) + r"(?![\w.-])"  # only where a path starts
            text = re.sub(pattern, token, text, flags=flags)
    return text


def _is_file_path(text: str) -> bool:
    """A known folder, a drive or share, or under an existing top folder (not a URL route)."""
    if text.startswith((_KNOWN, "\\\\")) or text[1:2] == ":":
        return True
    top = re.split(r"[\\/]", text[1:])[0]
    return bool(top) and os.path.isdir("/" + top)


def _mask(line: str, folders: list[str]) -> str:
    """Mask object addresses and file paths; numbers and the words after a path stay."""
    line = _hide_folders(_ADDR.sub("0xADDR", line), [(folder, _KNOWN) for folder in folders])
    line = _QUOTED_PATH.sub(lambda m: "<path>" if _is_file_path(m[2]) else m[0], line)
    line = _KNOWN_PATH.sub("<path>", line)
    return _PATH.sub(lambda m: "<path>" if _is_file_path(m[0]) else m[0], line)


def _digest(text: str, folders: list[tuple[str, str]]) -> str:
    """A short hash of the whole error text with only the run's own names masked.

    Every other path, number and word counts: in doubt two failures are different.
    """
    # A run's folder can also stand inside another path, then without its drive or first slash.
    inner = [(re.sub(r"^(?:[A-Za-z]:)?[\\/]+", "", folder), token) for folder, token in folders
             if token in ("<basetemp>", "<project>")]
    text = _hide_folders(_hide_folders(_OBJECT_AT.sub("at 0xADDR", text), folders), inner)
    text = _TEMP_NAME.sub(r"\1<random>", text)
    text = _DASHED_NAME.sub(r"\1<random>", text)
    return hashlib.sha256(text.encode("utf-8", "backslashreplace")).hexdigest()[:12]


def _hide_environ(text: str) -> str:
    """Cut the braces of ``environ({...})`` reprs; drop only diff lines repeating an entry."""
    if "environ({" not in text:
        return text
    entries = [f"{key!r}: " for key in os.environ]
    lines = [_ENVIRON.sub("environ({<cut>})", line) for line in text.splitlines()]
    return "\n".join(line for i, line in enumerate(lines)
                     if i == 0 or not any(entry in line for entry in entries))


def _where(frame: tuple | None, root: Path) -> str:
    """``file:line`` of a frame, relative to the project when inside it."""
    if frame is None:
        return ""
    path = Path(frame[0])
    try:
        shown = path.relative_to(root).as_posix()
    except ValueError:
        shown = path.name
    return f"{shown}:{frame[1]}"


def _shown(config, nodeid: str) -> str:
    """*nodeid* as pytest -v prints it: its file relative to the folder pytest started in."""
    file_part, sep, rest = nodeid.partition("::")
    started = str(config.invocation_params.dir)
    if same_file(started) == same_file(str(config.rootpath)):
        return nodeid
    path = os.path.join(str(config.rootpath), file_part)
    try:
        shown = os.path.relpath(path, started)
    except ValueError:  # another drive: pytest prints the full path
        shown = os.path.normpath(path)
    return shown + sep + rest


def _whole_text(error: BaseException, depth: int = 5) -> str:
    """The error with its notes, the errors of a group and the one before it, as pytest prints."""
    parts = [f"{type(error).__name__}: {error}", *map(str, getattr(error, "__notes__", ()))]
    members = getattr(error, "exceptions", ())
    before = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    inner = [*(members if isinstance(members, (list, tuple)) else ()), before]
    if depth:
        parts += [_whole_text(e, depth - 1) for e in inner if isinstance(e, BaseException)]
    return "\n".join(parts)


def _build_record(node, excinfo, nodeid: str) -> dict:
    """One failure record: how pytest shows the test and the answer's texts."""
    error = excinfo.value
    frames = [(str(e.path), e.lineno + 1) for e in excinfo.traceback]  # outermost first
    root = _project_root(Path(str(node.path)), Path(str(node.config.rootpath)))
    test_file = same_file(str(node.path))
    own = [f for f in frames if same_file(f[0]) == test_file]
    raised_at = _where(frames[-1] if frames else None, root)
    test_line = _where(own[-1], root) if own else raised_at
    message = str(error)
    name = type(error).__name__
    text = _hide_environ(f"{name}: {message}" if message else name)
    folders = _project_folders(root, node.config)
    digest = _digest(_hide_environ(_whole_text(error)), folders)
    first = _mask(text.splitlines()[0], [folder for folder, _ in folders])
    return {
        "shown": _shown(node.config, nodeid),
        "text": {
            "error": text,  # whole: the parent shortens it
            "test_line": test_line,
            "raised_at": raised_at,
            "signature": f"{test_line} #{digest} {first}",
        },
    }


def pytest_exception_interact(node, call, report) -> None:
    """Append one JSON line for each failure (setup, call or teardown)."""
    target = _state["file"]
    if target is None or call.excinfo is None:
        return
    try:
        record = _build_record(node, call.excinfo, report.nodeid)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    # A hook that raises turns the run into an internal error and changes the verdict;
    # reading a foreign exception can raise anything.
    except Exception as exc:  # noqa: BLE001
        print(f"[fl-failure-text] no text for {report.nodeid}: {exc!r}", file=sys.stderr)


if __name__.startswith(PREFIX):
    _activate()


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 10:00 [python-coder]: The plugin half of _fl_failure_text.py. (#fast-lane/BO-2400a-4-v)
# - 2026-12-29 16:00 [python-coder]: Lines and masks are relative to the repository, not to pytest's rootdir: in a project without pytest settings the red and the green check gave one failure two signatures. (#DK-900b-1-iii)
# - 2026-12-29 20:00 [python-coder]: Moved here from _fl_failure_text.py. The signature also holds a hash of the whole text: its first line alone, with all paths masked, was equal for failures that differ. (#fast-lane/BO-2400a-4-v)
# - 2026-12-30 [python-coder]: The record holds the whole text, and a random name without a digit is masked after a "-" prefix. (#fast-lane/BO-2400a-4-vi)
# ====================================================================
