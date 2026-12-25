"""Stands in for the shared commit step ``scripts/commit_changes.py`` in a private install copy.

It records every call (arguments, message, file contents) beside the workspace, then commits
exactly the named paths with git, so the temporary repository shows what a stage save brought in.
A file ``commit-answer.json`` beside the workspace makes it answer that instead and commit nothing.
"""

import json
import subprocess
import sys
from pathlib import Path

_WITH_VALUE = ("--message-file", "--workspace", "--run", "--ac-id")


def main(argv: list[str]) -> int:
    options: dict[str, str] = {}
    flags: list[str] = []
    named: list[str] = []
    rest = list(argv)
    while rest:
        item = rest.pop(0)
        if item in _WITH_VALUE:
            options[item] = rest.pop(0)
        elif item.startswith("-"):
            flags.append(item)
        else:
            named.append(item)
    workspace = Path(options.get("--workspace", ".")).resolve()
    paths = [(workspace / item).resolve().relative_to(workspace).as_posix() for item in named]
    message = Path(options["--message-file"]).read_text(encoding="utf-8")
    call = {
        "argv": argv, "flags": flags, "paths": paths, "message": message,
        "files": {p: (workspace / p).read_bytes().decode("utf-8") for p in paths
                  if (workspace / p).is_file()},
    }
    with open(workspace.parent / "commit-calls.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(call) + "\n")

    forced = workspace.parent / "commit-answer.json"
    if forced.is_file():
        sys.stdout.write(forced.read_text(encoding="utf-8") + "\n")
        return 1

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                              encoding="utf-8", check=False)

    added = git("add", "--", *paths)
    if added.returncode:
        sys.stderr.write(added.stderr)
        return 2
    if git("diff", "--cached", "--quiet", "--", *paths).returncode == 0:
        status = "nothing_to_commit"
    else:
        done = git("commit", "-q", "-m", message, "--", *paths)
        if done.returncode:
            sys.stderr.write(done.stderr)
            return 2
        status = "committed"
    sys.stdout.write(json.dumps({"answer_version": 1, "status": status, "paths": paths}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
