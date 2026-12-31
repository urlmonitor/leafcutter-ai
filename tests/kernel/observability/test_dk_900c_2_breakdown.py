"""DK-900c-2: a run's breakdown lists every step; its total is the sum of its live records."""

from __future__ import annotations

import json
import subprocess
import sys

from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_usage_support as sup

#: (input, output, cache write, cache read, total) of the four model steps in the mock data.
LIVE = {
    "nr-0301-2": (6200, 3900, 14800, 0, 24900),
    "nr-0301-4": (7100, 7400, 18300, 12400, 45200),
    "nr-0301-6": (5800, 2600, 16900, 8300, 33600),
    "nr-0301-9": (4300, 3100, 13600, 6200, 27200),
}
SIXTEEN = [f"nr-0301-{n}" for n in range(1, 17)]


def _row(row):
    return tuple(row[name] for name in sup.FIELDS)


def test_breakdown_lists_all_sixteen_steps_in_run_order_with_code_steps_at_zero(tmp_path):
    # covers: DK-900c-2
    # angle: criterion
    steps = sup.shown(sup.mock_run(FileRunStore(tmp_path), sup.BUILD), sup.BUILD)["steps"]

    assert [s["step_id"] for s in steps] == SIXTEEN  # nr-10 after nr-9: run order, not by id
    assert [s["node_id"] for s in steps] == [
        n["node_id"] for n in sup.mock_records("GraphNodeRun", sup.BUILD)]
    assert [_row(s) for s in steps] == [LIVE.get(i, (0, 0, 0, 0, 0)) for i in SIXTEEN]
    assert [s["model_id"] for s in steps] == [sup.MODEL if i in LIVE else None for i in SIXTEEN]


def test_run_total_is_the_per_field_sum_of_live_records(tmp_path):
    # covers: DK-900c-2
    # angle: criterion
    store = sup.mock_run(FileRunStore(tmp_path), sup.BUILD)
    summed = tuple(sum(column) for column in zip(*LIVE.values(), strict=True))
    assert summed == (23400, 17000, 63600, 26900, 130900)

    assert _row(sup.shown(store, sup.BUILD)["totals"]) == summed
    sup.add_step(store, sup.BUILD, "nr-practice", "review",
                 sup.usage_of(999, 999, 999, 999), "scripted")

    totals = sup.shown(store, sup.BUILD)["totals"]
    assert _row(totals) == summed, "an offline record was summed"


def test_paused_step_and_its_continuation_are_two_rows(tmp_path):
    # covers: DK-900c-2
    # angle: criterion
    shown = sup.shown(sup.mock_run(FileRunStore(tmp_path), sup.PLAN), sup.PLAN)

    assert [(s["step_id"], s["node_id"], s["total_tokens"]) for s in shown["steps"]] == [
        ("nr-0201-1", "assemble_context", 0), ("nr-0201-2", "itpo_enrich", 34400),
        ("nr-0201-3", "itpo_enrich", 31400)]
    assert _row(shown["totals"]) == (6600, 4700, 28400, 26100, 65800)


def test_breakdown_reads_run_store_files_only_without_langgraph_or_checkpoint_db(tmp_path):
    # covers: DK-900c-2
    # angle: reachability
    sup.mock_run(FileRunStore(tmp_path), sup.BUILD)
    code = (
        "import json, sys\n"
        "opened = []\n"
        "sys.addaudithook(lambda event, args: opened.append(event) "
        "if event == 'sqlite3.connect' else None)\n"
        "from kernel.persistence.run_store import FileRunStore\n"
        "from kernel.observability.run_usage import breakdown\n"
        "shown = breakdown(FileRunStore(sys.argv[1]), sys.argv[2])\n"
        "graph = sorted(m for m in sys.modules if m.split('.')[0].startswith('lang'))\n"
        "print(json.dumps([len(shown['steps']), shown['totals']['total_tokens'], "
        "graph, opened]))\n")

    done = subprocess.run([sys.executable, "-c", code, str(tmp_path), sup.BUILD],
                          cwd=sup.ROOT, capture_output=True, encoding="utf-8", check=False)

    assert done.returncode == 0, done.stderr
    steps, total, graph_modules, opened = json.loads(done.stdout)
    assert (steps, total) == (16, 130900)
    assert [m for m in graph_modules if m.startswith(("langgraph", "langchain"))] == []
    assert opened == [] and list(tmp_path.rglob("checkpoints.sqlite*")) == []
