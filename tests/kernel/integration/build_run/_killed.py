"""Drives a build run in a process of its own that stops where a test will kill it.

    python -I _killed.py <answers.py> <install> <model|code> <marker> <workspace> <run id> <settings>

``model``: inside the coder's call. ``code``: inside the commit step, after the commit was made and
before the run noted it. The marker file says the point is reached; the process then only waits.
"""

import importlib.util
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> None:
    answers_file, install, point, marker, workspace, run_id, settings = argv
    install_root = Path(install)
    sys.path.insert(0, str(install_root))
    spec = importlib.util.spec_from_file_location("build_answers", answers_file)
    assert spec is not None and spec.loader is not None, answers_file
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)

    from kernel.graphs import build_run
    from kernel.graphs.workspace_steps import tree
    from kernel.standalone_agent import graph_node

    answers.install(setattr, [], [], tests="red")

    def hang(*_args: object) -> None:
        Path(marker).write_text("here", encoding="utf-8")
        time.sleep(600)

    if point == "model":
        real = graph_node.run_assignment

        def assigned(assignment, **parameters):
            if assignment["role"] == "python-coder":
                hang()
            return real(assignment, **parameters)

        graph_node.run_assignment = assigned
    else:
        setattr(tree.Ledger, "moved_to", hang)

    build_run.start_build_run(
        build_run.BuildRequest(answers.AC_ID), install_root=install_root,
        workspace=Path(workspace), run_id=run_id, settings_file=Path(settings))


if __name__ == "__main__":
    main(sys.argv[1:])
