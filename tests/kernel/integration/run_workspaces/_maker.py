"""A fake workspace maker that answers `locate` and `list` in the shape of the real one.

The route is handed a folder only, so the run can learn the workspace's kind and slug from the
maker alone. The answers follow a real `locate`: the folder, the slug and the line of work come
from the workspace's marker, and the folder's name does not have to be the slug.
"""

from __future__ import annotations

import json
import logging
import os
import signal
from pathlib import Path
from typing import Any

_SCRIPT = '''import json, os, sys
from pathlib import Path

entry = json.loads((Path(__file__).resolve().parent / "maker_entry.json").read_text("utf-8"))
argv = sys.argv[1:]


def arg(name):
    return argv[argv.index(name) + 1] if name in argv else None


def same(path):
    return os.path.normcase(os.path.realpath(path))


def answer(code, **fields):
    status = "ok" if code == "OK" else "refused"
    print(json.dumps({"schema_version": 1, "status": status, "code": code, "verb": argv[0],
                      "message": code, **fields}))
    sys.exit(0 if status == "ok" else 2)


if argv[0] == "list":
    answer("OK", workspaces=[entry])
if argv[0] == "locate":
    path, slug = arg("--path"), arg("--slug")
    if (path and same(path) == same(entry["workspace_path"])) or slug == entry["slug"]:
        fields = {key: value for key, value in entry.items() if key != "state"}
        marker = {key: entry[key] for key in ("kind", "slug", "branch", "state")}
        answer("OK", **fields, worktree_path=entry["workspace_path"], marker=marker,
               workspace_action="located", line_of_work="existing", created=False,
               fetch="skipped")
    answer("NOT_FOUND")
answer("NOT_FOUND")
'''


def _child_then_silence(verb: str, otherwise: str = "") -> str:
    """A maker that, asked `verb`, waits on a process of its own which holds its output open."""
    return f"""import os, subprocess, sys, time
from pathlib import Path
if {verb!r} in ("", sys.argv[1]):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with open(Path(__file__).parent / "child.pids", "a") as pids:
        pids.write(f"{{child.pid}}\\n")
    time.sleep(60)
{otherwise}
"""


#: Whatever it is asked, it leaves a child holding its output and does not answer.
LEAVES_A_CHILD = _child_then_silence("")


def write_maker(install: Path, script: str) -> None:
    """Replace the install's maker by a script of these lines."""
    (install / "scripts" / "worktree.py").write_text(script, encoding="utf-8")


def partly_made_maker(*, listed_path: Path | None = None, state: str = "incomplete",
                      list_hangs: bool = False) -> str:
    """A maker whose `locate` does not name its workspace and whose `list` does.

    `locate` refuses INCOMPLETE; for `state="half-cleared"` it answers ok, naming no kind or
    slug, with the state in the marker, as the maker does for a stopped clearing.
    """
    said: dict[str, Any] = {"status": "refused", "code": "INCOMPLETE", "message": "partly made"}
    code = 2
    if state == "half-cleared":
        said = {"status": "ok", "code": "OK", "workspace_path": str(listed_path),
                "marker": {"state": state}}
        code = 0
    entry = {"kind": "ac", "slug": "partly-made", "branch": "ac/partly-made",
             "workspace_path": str(listed_path), "state": state}
    listing = {"status": "ok", "code": "OK", "workspaces": [entry]}
    refuse = f"""if sys.argv[1] == "locate":
    print({json.dumps(said)!r})
    sys.exit({code})"""
    if list_hangs:
        return _child_then_silence("list", refuse)
    return f"""import sys
{refuse}
print({json.dumps(listing)!r})
"""


def end_children(install: Path) -> None:
    """End the processes a fake maker left behind."""
    pids = install / "scripts" / "child.pids"
    for pid in pids.read_text().split() if pids.is_file() else []:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except OSError as exc:
            logging.getLogger(__name__).info("the maker's child had ended: %s", exc)


def install_maker(
        install: Path, workspace: Path, *, slug: str, branch: str) -> dict[str, str | None]:
    """Make the install's maker know `workspace`; return the workspace as status must name it."""
    path = str(workspace.resolve())
    entry = {"kind": "ac", "slug": slug, "branch": branch, "workspace_path": path,
             "workspace_path_posix": workspace.resolve().as_posix(), "state": "ready"}
    (install / "scripts" / "worktree.py").write_text(_SCRIPT, encoding="utf-8")
    (install / "scripts" / "maker_entry.json").write_text(json.dumps(entry), encoding="utf-8")
    return {"kind": "ac", "slug": slug, "branch": branch, "path": path, "state": "ready",
            "state_reason": None}
