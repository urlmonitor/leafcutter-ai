"""The worker of answer/_worker.py, with the 25-record analyst and a usage of its own.

    python -I _worker.py <code root> <install root> <calls file> <run id> --resume <interaction>

Each provider call of the business analyst is appended to ``analyst-calls.jsonl`` beside the
calls file.
"""

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: What the second business-analyst step reports.
EDIT_USAGE = {"input_tokens": 30000, "output_tokens": 1000, "cache_write_tokens": 400,
              "cache_read_tokens": 600, "calls": 1}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    code_root, _, calls_file, *_ = argv
    sys.path.insert(0, code_root)
    analyst = _load("edit_analyst", HERE / "_analyst.py")
    base = _load("answer_worker", HERE.parent / "answer" / "_worker.py")

    from kernel.contracts.capability import Usage
    from kernel.standalone_agent import graph_node, output, providers

    def noted(goal: str) -> None:
        with open(Path(calls_file).parent / "analyst-calls.jsonl", "a", encoding="utf-8") as log:
            log.write(json.dumps({"goal": goal}) + "\n")

    output.write_batch = analyst.publish
    providers._FAMILIES["ba"] = analyst.wrapped(providers._FAMILIES["ba"], noted=noted)
    real = graph_node.run_assignment

    def measured(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        if assignment["role"] == "business-analyst":
            usage = Usage.model_validate({"provider": "host", **EDIT_USAGE})
            result = result.model_copy(update={"usage": [usage]})
        return invocation, result

    graph_node.run_assignment = measured
    return base.main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
