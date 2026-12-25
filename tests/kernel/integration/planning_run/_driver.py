"""Drives the planning graph from an installed copy, one fresh process per command.

    python -I _driver.py <answers.py> <install> start <workspace> <run id> <settings> <flow>
    python -I _driver.py <answers.py> <install> resume <run id> <decision json>
    python -I _driver.py <answers.py> <install> state <run id>

The kernel comes from the install alone: no replaced runner, no source checkout.
"""

import importlib.util
import json
import sys
from pathlib import Path


def main(argv: list[str]) -> None:
    answers_file, install, command, *rest = argv
    install_root = Path(install)
    sys.path.insert(0, str(install_root))
    spec = importlib.util.spec_from_file_location("planning_answers", answers_file)
    assert spec is not None and spec.loader is not None, answers_file
    answers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(answers)

    from kernel.graphs import plan_feature
    from kernel.standalone_agent.families.planning import family

    for module in (plan_feature, family):
        assert Path(str(module.__file__)).resolve().is_relative_to(install_root.resolve()), module
    family.STAGES.update(answers.replacements(family))

    if command == "state":
        state = plan_feature.read_planning_state(rest[0], install_root=install_root)
        keys = ("route", "pt_outcome", "paused_at_gate", "ac_ids", "branch", "priority", "request")
        print(json.dumps({key: state.get(key) for key in keys}))
        return
    if command == "start":
        workspace, run_id, settings, flow = rest
        request = plan_feature.PlanningRequest(
            text=answers.REQUEST, component=answers.COMPONENT, flow=flow,
            nodes=("detail", "notify"))
        outcome = plan_feature.start_planning_run(
            request, install_root=install_root, workspace=Path(workspace), run_id=run_id,
            settings_file=Path(settings))
    else:
        outcome = plan_feature.resume_planning_run(
            rest[0], json.loads(rest[1]), install_root=install_root)
    gate = outcome.gate
    print(json.dumps({"status": outcome.status,
                      "gate": gate and {"gate_id": gate.gate_id, "stage": gate.stage}}))


if __name__ == "__main__":
    main(sys.argv[1:])
