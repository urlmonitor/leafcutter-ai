"""
MODULE: kernel.standalone_agent.families.planning.design_fields.folder_room
GOAL: Say how much room the test folders of a design have, as the commit check for folder
    density decides it: the facts the test designer is given and the refusal of a design that
    puts a new test file into a full folder.
BUSINESS CONTEXT: DK-900d-1-xi. A design that names a full folder is refused only at the build
    start, after the planning run is paid for. What counts as a file, the limit and the folders
    set aside stay in the installed hook; nothing here restates one.
ARCHITECTURE: The parent functions (offered, refusals) run this same file as its own process,
    <hook folder> <workspace>, with the new files per folder as JSON on standard input, because
    the hook reads its configuration and its repository when it is imported. The top imports are
    therefore the standard library only. In a git repository the files of the index count, as at
    a commit; elsewhere the files on disk. A design names no test file: the test writer writes
    <target_dir>/<name>.py, several tests may share one new file, and an existing file is used
    when <name>.py is there or the description names a test file of the folder by its path.
"""

# criterion: DK-900d-1-xi
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from typing import Any

_HOOKS = "scripts/commit_guardian"
_PATH_IN_TEXT = re.compile(r"[\w.\-]+(?:/[\w.\-]+)+")
_FULL = "No further file fits here. A new folder directly below it is allowed."


def _folder(path: str) -> str:
    """A folder as the hook names one."""
    return PurePosixPath(path.replace("\\", "/")).as_posix()


def _ask(
    install_root: Path, workspace: Path, added: dict[str, int], fail: Any,
) -> dict[str, dict[str, Any]]:
    """Per folder: its files, the files it may hold and whether ``added`` more are refused."""
    from kernel.standalone_agent.families.planning import validators  # noqa: PLC0415  (parent)

    arguments = [str(install_root / _HOOKS), str(workspace)]
    return json.loads(validators.run_script(
        install_root, Path(__file__), arguments, json.dumps(added), fail))


def offered(install_root: Path, workspace: Path, report: dict[str, Any]) -> dict[str, Any]:
    """The count, limit and full marker of every test folder the pre-pass offers."""
    from kernel.standalone_agent.errors import fail_admission  # noqa: PLC0415  (parent)

    folders = {_folder(item["path"]): 1 for entry in report["records"]
               for item in entry["test_dirs"]}
    if not folders:
        return {}
    shown = {}
    for folder, room in _ask(install_root, workspace, folders, fail_admission).items():
        shown[folder] = {"files": room["files"], "may_hold": room["may_hold"],
                         **({"full": _FULL} if room["refused"] else {})}
    return shown


def _new_files(workspace: Path, folder: str, entries: list[dict[str, Any]]) -> tuple[int, list[str]]:
    """How many test files one record adds to a folder, and the tests that go into them.

    Test files the descriptions name directly in the folder count one each; the other tests
    that go into no existing file share one.
    """
    named_new: set[str] = set()
    new_tests, unnamed = [], []
    for entry in entries:
        paths = {path.rstrip(".") for path in
                 _PATH_IN_TEXT.findall(str(entry.get("description") or ""))}
        files = {path for path in paths
                 if _folder(str(PurePosixPath(path).parent)) == folder
                 and PurePosixPath(path).name.startswith("test_") and path.endswith(".py")}
        new = {path for path in files if not (workspace / path).is_file()}
        name = str(entry.get("name"))
        if new:
            named_new |= new
            new_tests.append(name)
        elif not files and not (workspace / folder / f"{name}.py").is_file():
            unnamed.append(name)
    return len(named_new) or int(bool(unnamed)), new_tests + unnamed


def refusals(
    install_root: Path, workspace: Path, designed: list[tuple[str, dict[str, Any]]],
) -> list[str]:
    """The faults of the drafted designs that put a new test file into a full folder.

    The new files of all records are added up: each record is built and committed in turn.

    Args:
        install_root: The resolved install root, which holds the commit check.
        workspace: The resolved consumer workspace.
        designed: The id and drafted data of every record whose design is checked.

    Returns:
        list[str]: One fault per record and refused folder.
    """
    from kernel.standalone_agent.errors import fail_output_rejected  # noqa: PLC0415  (parent)

    added: dict[str, int] = {}
    places = []
    for ac_id, data in designed:
        folders: dict[str, list[dict[str, Any]]] = {}
        for entry in data.get("test_spec") or []:
            if isinstance(entry, dict) and entry.get("target_dir"):
                folders.setdefault(_folder(str(entry["target_dir"])), []).append(entry)
        for folder, entries in folders.items():
            count, tests = _new_files(workspace, folder, entries)
            if count:
                added[folder] = added.get(folder, 0) + count
                places.append((ac_id, folder, tests))
    if not added:
        return []
    rooms = _ask(install_root, workspace, added, fail_output_rejected)
    faults = []
    for ac_id, folder, tests in places:
        room = rooms[folder]
        if room["refused"]:
            faults.append(
                f"{ac_id}: test {', '.join(tests)} would put a new test file into {folder}/, "
                f"which holds {room['files']} files and may hold {room['may_hold']} (new files "
                f"of this design there: {added[folder]}). Use a new folder directly below it or "
                "a folder with room, or add the test to an existing test file there and name "
                "that file by its path in the description.")
    return faults


def _on_disk(folder: str) -> list[str]:
    """The files directly in a folder of a workspace that is no repository."""
    path = Path(folder)
    return [f"{folder}/{item.name}" for item in path.iterdir()
            if item.is_file()] if path.is_dir() else []


def main(argv: list[str]) -> int:
    """Print the room of the folders named on standard input, as the installed hook judges it."""
    hooks, workspace = argv
    os.chdir(workspace)  # the hook resolves its repository and its git calls from here
    sys.path.insert(0, hooks)
    # The hook is found through sys.path; its helpers are reached through it, not beside this file.
    import check_folder_density as density  # noqa: PLC0415

    try:
        tracked = density.get_index_files()
    except subprocess.CalledProcessError:  # git names no index here: the workspace is no repository
        tracked = None
    set_aside, _ = density.load_set_aside()
    rooms = {}
    for folder, more in json.load(sys.stdin).items():
        files = _on_disk(folder) if tracked is None else tracked
        count = density.count_files_per_folder(files).get(folder, 0)
        judged = set() if density.ground_for(folder, set_aside) else {folder}
        violations, _ = density._classify_folders(
            judged, {folder: count}, {folder: count + more})
        rooms[folder] = {"files": count, "may_hold": density.MAX_FILES_PER_FOLDER,
                         "refused": bool(violations)}
    sys.stdout.write(json.dumps(rooms))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-01 [python-coder]: New module. It lies in design_fields because the planning
#   folder itself holds as many files as the commit check allows. (#DK-900d-1-xi)
# ====================================================================
