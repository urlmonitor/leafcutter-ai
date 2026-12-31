"""The process that continues an answered planning run in these tests.

    python -I _worker.py <code root> <install root> <calls file> <run id> --resume <interaction>

It is the kernel's own worker with the installed route registry. Only two things are changed: the
scripted stand-ins of the planning-run tests are applied, and every specialist call is noted.
Any provider other than ``scripted`` stops the step, so no test can spend money.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

ANSWERS = Path(__file__).resolve().parent.parent / "_answers.py"


def scripted_only(load):
    """Wrap the settings loader of the planning steps so only the scripted provider passes."""
    def guarded(*args, **kwargs):
        settings = load(*args, **kwargs)
        assert settings.provider == "scripted", f"a test would call {settings.provider}"
        return settings

    return guarded


def main(argv: list[str]) -> int:
    code_root, install_root, calls_file, *args = argv
    sys.path.insert(0, code_root)
    spec = importlib.util.spec_from_file_location("planning_answers", ANSWERS)
    assert spec is not None and spec.loader is not None, ANSWERS
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)

    from kernel.graphs import worker
    from kernel.graphs.planning import models
    from kernel.standalone_agent import graph_node
    from kernel.standalone_agent.families.planning import family

    family.STAGES.update(answers.replacements(family))
    models.load_step_settings = scripted_only(models.load_step_settings)
    real = graph_node.run_assignment
    commits = Path(calls_file).parent / "commit-calls.jsonl"

    def noted(assignment, **parameters):
        saved = len(commits.read_text(encoding="utf-8").splitlines()) if commits.is_file() else 0
        with open(calls_file, "a", encoding="utf-8") as log:
            log.write(json.dumps(
                {"pid": os.getpid(), "commits_before": saved, "assignment": assignment}) + "\n")
        return real(assignment, **parameters)

    graph_node.run_assignment = noted
    return worker.main(args, install_root=Path(install_root))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
