"""Stands in, in a private install copy, for the three shared steps that would leave the machine.

``commit_changes.py``, ``sync_with_main.py`` and ``open_pr.py`` of the copy are this file; the one
that runs is told by its own file name. Every call is logged beside the workspace. The commit
stand-in commits exactly the named paths with git; nothing here pushes or opens anything.
"""

import json
import subprocess
import sys
from pathlib import Path

_WITH_VALUE = ("--message-file", "--workspace", "--title", "--title-file", "--body-file", "--base")


def main(argv: list[str]) -> int:
    step = Path(__file__).stem
    options: dict[str, str] = {}
    named: list[str] = []
    rest = list(argv)
    while rest:
        item = rest.pop(0)
        if item in _WITH_VALUE:
            options[item] = rest.pop(0)
        elif not item.startswith("-"):
            named.append(item)
    workspace = Path(options.get("--workspace", ".")).resolve()

    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                              encoding="utf-8", check=True)
        return done.stdout.strip()

    call: dict = {"step": step, "argv": argv}
    if step == "commit_changes":
        paths = [(workspace / p).resolve().relative_to(workspace).as_posix() for p in named]
        message = Path(options["--message-file"]).read_text(encoding="utf-8")
        git("add", "--", *paths)
        git("commit", "-q", "-m", message, "--", *paths)
        call.update(paths=paths, message=message)
        answer = {"answer_version": 1, "status": "committed", "paths": paths}
    elif step == "sync_with_main":
        head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
        answer = {
            "answer_version": 1, "status": "up_to_date", "reason_code": None, "reason": None,
            "judged_against": head, "head_before": head, "merge_sha": None,
            "deleted_shared_content": [], "conflicted_files": [], "check_sources_changed": [],
            "audit": {"compared_against": head, "files_differing": 0,
                      "result_tree": tree, "shared_tree": tree},
        }
    else:
        answer = {
            "answer_version": 1, "status": "opened", "reason_code": None, "reason": None,
            "pr_number": 301, "pr_url": "https://github.com/shop/plants/pull/301", "path_used": "stand-in",
            "head": git("branch", "--show-current"), "base": "main", "account": None,
            "detail": None,
        }
    with open(workspace.parent / "step-calls.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(call) + "\n")
    sys.stdout.write(json.dumps(answer) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
