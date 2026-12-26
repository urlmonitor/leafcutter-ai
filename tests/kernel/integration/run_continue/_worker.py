"""The process of one run in these tests, killed or held where a test says.

    python -I _worker.py <code root> <install root> <control dir> <settings> <build|planning>
                         <the worker's own arguments>

It is the kernel's own worker (``kernel.graphs.worker.main``) with the installed routes. Only the
model authors are the scripted stand-ins of the route's own tests. ``<control>/hang`` names where
the process stops until ``<control>/release`` exists: ``before:<gate>`` (inside that gate step),
``saved:<node>`` (the step's result.json is written, its checkpoint is not) or ``calling:<role>``
(that specialist's model call is launched and has not answered). Every start and every specialist
call is noted.
"""

import importlib.util
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
_HELD_AT_MOST = 900


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("recorded_answers", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _note(path: Path, entry: dict) -> None:
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


def _hold(control: Path) -> None:
    (control / "held").write_text(str(os.getpid()), encoding="utf-8")
    ends = time.monotonic() + _HELD_AT_MOST
    while not (control / "release").exists():
        assert time.monotonic() < ends, "nobody released or killed this process"
        time.sleep(0.1)


def _stand_ins(kind: str, control: Path, settings: Path) -> None:
    """The scripted authors of the route, its settings file and the note of every call."""
    from kernel.contracts.capability import Usage
    from kernel.standalone_agent import graph_node

    answers = _load(HERE.parent / f"{'build' if kind == 'build' else 'planning'}_run" / "_answers.py")
    route: Any
    if kind == "build":
        from kernel.graphs import build_run

        route = build_run
        answers.install(setattr, [], [], tests="red")
        entry = "start_build_run"
    else:
        from kernel.graphs import plan_feature
        from kernel.standalone_agent.families.planning import family

        route = plan_feature
        family.STAGES.update(answers.replacements(family))
        entry = "start_planning_run"
    real_start = getattr(route, entry)

    def start(request, **given):
        given["settings_file"] = settings
        return real_start(request, **given)

    setattr(route, entry, start)
    real = graph_node.run_assignment

    def noted(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        number = 1 + len(list(control.glob("call-*.json")))
        spent = {"input_tokens": 1000 * number + 7, "output_tokens": 100 * number + 3,
                 "cache_write_tokens": 10 * number, "cache_read_tokens": 20 * number, "calls": 1}
        (control / f"call-{number}.json").write_text(json.dumps(
            {"pid": os.getpid(), "role": assignment["role"], "usage": spent}), encoding="utf-8")
        usage = [Usage.model_validate({"provider": "host", **spent})]
        return invocation, result.model_copy(update={"usage": usage})

    graph_node.run_assignment = noted


def _stops(control: Path) -> None:
    """Hold the process at the place ``<control>/hang`` names."""
    hang = control / "hang"
    where = hang.read_text(encoding="utf-8") if hang.is_file() else ""
    point, _, node = where.partition(":")
    if point == "before":
        from kernel.graphs.build_run import gate_steps

        real_gate = gate_steps._gate

        def gate(env, state, stage, *args):
            if stage == node:
                _hold(control)
            return real_gate(env, state, stage, *args)

        gate_steps._gate = gate
    elif point == "saved":
        from kernel.persistence.run_store import FileRunStore

        real_append = FileRunStore.append_step_run

        def append(store, run_id, step):
            stored = real_append(store, run_id, step)
            if stored.node_id == node:
                _hold(control)
            return stored

        setattr(FileRunStore, "append_step_run", append)
    elif point == "calling":
        from kernel.graphs import model_step

        real_traced = model_step.traced_call

        @contextmanager
        def launched(on_launch, on_never_started):
            with real_traced(on_launch, on_never_started) as trace:
                if on_launch.args[0] == node:  # the role the call record is opened for
                    trace.launching()  # what the live provider does; scripted launches nothing
                    _hold(control)
                yield trace

        setattr(model_step, "traced_call", launched)


def main(argv: list[str]) -> int:
    code_root, install_root, control_dir, settings, kind, *args = argv
    sys.path.insert(0, code_root)
    control = Path(control_dir)
    _note(control / "starts.jsonl", {"pid": os.getpid(), "args": args})

    from kernel.graphs import worker

    _stand_ins(kind, control, Path(settings))
    _stops(control)
    return worker.main(args, install_root=Path(install_root))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
