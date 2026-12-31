"""A real watching process that stops inside the woken run until it is killed.

    python -I _held_watcher.py <code root> <install root> <control dir> <run id> <hold point>

It is the kernel's own watcher. Only the reading of GitHub is replaced by finished checks, so the
process needs no `gh`. The hold point is `before-the-graph` (the run says running, the graph has
not taken the news) or `before-waiting-again` (the graph has taken it, the run still says
running, not yet that it waits at the merge question). It writes its process id to <control dir>/held when it is there.
"""

import os
import sys
import time
from pathlib import Path
from typing import Any

_HELD_AT_MOST = 600


def main() -> int:
    root, install, control, run_id, hold_at = sys.argv[1:6]
    sys.path.insert(0, root)
    from kernel.contracts.enums import RunStatus
    from kernel.graphs import runtime
    from kernel.graphs.build_run import api
    from kernel.graphs.pr_watch import watcher

    def hold(*_: Any, **__: Any) -> None:
        (Path(control) / "held").write_text(str(os.getpid()), encoding="utf-8")
        time.sleep(_HELD_AT_MOST)

    real_status = runtime.set_run_status

    def set_status(store: Any, name: str, status: Any, *args: Any, **kwargs: Any) -> Any:
        if status is RunStatus.WAITING_HUMAN:  # the question
            hold()
        return real_status(store, name, status, *args, **kwargs)

    if hold_at == "before-the-graph":
        setattr(api, "drive", hold)  # a stand-in of another shape
    else:
        setattr(runtime, "set_run_status", set_status)
    event = {"event": "checks", "checks_done": 6, "checks_total": 6, "merged": False}
    watcher._event = lambda *_: (event, "a" * 40)
    return watcher.main([run_id, "0.2", ""], install_root=Path(install))


if __name__ == "__main__":
    sys.exit(main())
