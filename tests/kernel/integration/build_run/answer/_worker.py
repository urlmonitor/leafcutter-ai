"""The process that continues an answered build run in these tests.

    python -I _worker.py <code root> <install root> <calls file> <run id> --resume <interaction>

It is the kernel's own worker with the installed route registry. Only two things are changed: the
stand-ins of the build-run tests are applied (their test writer proposes red tests), and every
specialist call is noted. Any provider other than ``scripted`` stops the step, so no test can
spend money.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

ANSWERS = Path(__file__).resolve().parent.parent / "_answers.py"


def main(argv: list[str]) -> int:
    code_root, install_root, calls_file, *args = argv
    sys.path.insert(0, code_root)
    spec = importlib.util.spec_from_file_location("build_answers", ANSWERS)
    assert spec is not None and spec.loader is not None, ANSWERS
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)

    from kernel.graphs import worker
    from kernel.graphs.workspace_steps import models
    from kernel.standalone_agent import graph_node

    answers.install(setattr, [], [], tests="red")
    load = models.load_step_settings

    def scripted_only(*a, **k):
        settings = load(*a, **k)
        assert settings.provider == "scripted", f"a test would call {settings.provider}"
        return settings

    models.load_step_settings = scripted_only
    real = graph_node.run_assignment

    def noted(assignment, **parameters):
        with open(calls_file, "a", encoding="utf-8") as log:
            log.write(json.dumps({"pid": os.getpid(), "assignment": assignment}) + "\n")
        return real(assignment, **parameters)

    graph_node.run_assignment = noted
    return worker.main(args, install_root=Path(install_root))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
