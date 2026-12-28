"""One `leafcutter` command in its own process, with what it did written to a report file.

    python -I _command.py <code root> <install> <report> <barrier or -> <spy or real> <args...>

With ``spy`` the one detached start of the watching is replaced by a note of the run id, so no
process is started. The report also names every `gh` the command itself started and every
LangGraph module it loaded. Not a test module.
"""

import json
import subprocess
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    code_root, install_root, report, barrier, mode, *args = argv
    sys.path.insert(0, code_root)
    deadline = time.monotonic() + 60
    while barrier != "-" and not Path(barrier).exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    seen: dict = {"started": [], "gh": []}
    real = subprocess.Popen.__init__

    def noted(self, command, *rest, **options):
        if isinstance(command, (list, tuple)) and Path(str(command[0])).stem.lower() == "gh":
            seen["gh"].append([str(word) for word in command])
        real(self, command, *rest, **options)

    setattr(subprocess.Popen, "__init__", noted)
    if mode == "spy":
        try:
            from kernel.graphs.pr_watch import watcher
        except ImportError:
            pass  # not built yet: the command then answers without a watch block
        else:
            watcher.start_watching = lambda run_id, **_: seen["started"].append(run_id)
    from kernel.standalone_agent.cli import main as command_line

    code = command_line(args, install_root=Path(install_root))
    seen["langgraph"] = sorted(name for name in sys.modules if name.startswith("langgraph"))
    Path(report).write_text(json.dumps(seen), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
