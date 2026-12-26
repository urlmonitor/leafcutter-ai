"""One command of the run command surface as its own process.

    python -I _command.py <code root> <install root> <worker-command json|null> <go file|-> <cmd...>

With ``null`` it is exactly what the installed launcher calls
(``kernel.standalone_agent.cli.main``), and a continued run gets the production worker. With a
worker command it is ``kernel.graphs.cli.main`` with that seam. With a go file the process loads
first and runs the command when the file appears, so two commands can start together.
"""

import json
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    code_root, install, worker, go, *command = argv
    sys.path.insert(0, code_root)
    from kernel.graphs import cli
    from kernel.standalone_agent.cli import main as installed

    if go != "-":
        Path(f"{go}.{Path.cwd().name}").touch()
        ends = time.monotonic() + 120
        while not Path(go).exists():
            assert time.monotonic() < ends, "never told to go"
            time.sleep(0.01)
    worker_command = json.loads(worker)
    if worker_command is None:
        return installed(command, install_root=Path(install))
    return cli.main(command, install_root=Path(install), worker_command=worker_command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
