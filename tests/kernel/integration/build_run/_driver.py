"""Drives the build route from an installed copy, one fresh process per command.

    python -I _driver.py <answers.py> <install> <tests kind> start <workspace> <run id> <settings>
    python -I _driver.py <answers.py> <install> <tests kind> resume <run id> <decision json>

The kernel comes from the install alone: no source checkout.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

_GH = Path(__file__).resolve().parents[1] / "run_feedback" / "_gh_stand_in.py"


def main(argv: list[str]) -> None:
    answers_file, install, tests, command, *rest = argv
    install_root = Path(install)
    sys.path.insert(0, str(install_root))
    spec = importlib.util.spec_from_file_location("build_answers", answers_file)
    assert spec is not None and spec.loader is not None, answers_file
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)

    if "GH_STAND_IN_STATE" in os.environ:  # -I ignores the PYTHONPATH that redirects `gh`
        found = importlib.util.spec_from_file_location("gh_stand_in", _GH)
        assert found is not None and found.loader is not None, _GH
        stand_in = importlib.util.module_from_spec(found)
        found.loader.exec_module(stand_in)
        stand_in.redirect()

    from kernel.graphs import build_run

    assert Path(str(build_run.__file__)).resolve().is_relative_to(install_root.resolve())
    calls: list = []
    answers.install(setattr, calls, [], tests=tests)

    if command == "start":
        workspace, run_id, settings = rest
        outcome = build_run.start_build_run(
            build_run.BuildRequest(answers.AC_ID), install_root=install_root,
            workspace=Path(workspace), run_id=run_id, settings_file=Path(settings))
    else:
        outcome = build_run.resume_build_run(
            rest[0], json.loads(rest[1]), install_root=install_root)
    gate = outcome.gate
    print(json.dumps({
        "status": outcome.status, "roles": [call["role"] for call in calls],
        "gate": gate and {"stage": gate.stage, "choices": sorted(gate.choices)}}))


if __name__ == "__main__":
    main(sys.argv[1:])
