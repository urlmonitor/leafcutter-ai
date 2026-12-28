"""Stands in for ``open_pr.py`` in the private install of the merge-question tests.

It pushes the run's branch to the bare origin (git's ``insteadOf`` points the GitHub address
there) and answers with pull request 1602, which the GitHub stand-in serves from that repository.
Imported instead of run, it is the deployed module (beside it as ``open_pr_deployed.py``), because
the shared merge step takes the account settling from ``open_pr``.
"""

import json
import subprocess
import sys
from pathlib import Path

NUMBER = 1602
URL = f"https://github.invalid/shop/plants/pull/{NUMBER}"


def main(argv: list[str]) -> int:
    workspace = Path(argv[argv.index("--workspace") + 1]).resolve()

    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(workspace), *args], capture_output=True,
                              encoding="utf-8", check=True)
        return done.stdout.strip()

    branch = git("branch", "--show-current")
    git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    with open(workspace.parent / "step-calls.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps({"step": "open_pr", "argv": argv}) + "\n")
    sys.stdout.write(json.dumps({
        "answer_version": 1, "status": "opened", "reason_code": None, "reason": None,
        "pr_number": NUMBER, "pr_url": URL, "path_used": "stand-in", "head": branch,
        "base": "main", "account": None, "detail": None}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
else:
    import open_pr_deployed

    globals().update({name: value for name, value in vars(open_pr_deployed).items()
                      if not name.startswith("__")})
