"""KM-400g-2: an answer says how current it is, and no answer never looks like an empty one."""

import pytest

import knowledge.ask.questions as questions

from knowledge.errors import BackendUnavailable
from tests.knowledge._km_400g_support import (
    LEAK_MARKER,
    SETTINGS,
    Store,
    ask,
    commit,
    family,
    git,
    record,
    repository,
    requirement,
)


def _graph_line(text):
    return next(line for line in text.splitlines() if line.startswith("Graph:"))


def test_freshness_is_measured_against_real_git_history(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: criterion
    first, _, last = repository(tmp_path, commits=3)

    def line(sha):
        code, out, _ = ask(monkeypatch, capsys, Store(family(), sha=sha), "tests", "G-1a-1", root=tmp_path)
        assert code == 0, "an outdated answer is still an answer"
        assert "nmerged work is not" in out
        return _graph_line(out)

    current = line(last)
    assert last[:9] in current and "same as local origin/main" in current and "OUTDATED" not in current
    behind = line(first)
    assert first[:9] in behind and "OUTDATED" in behind and "2 commits behind" in behind
    ahead = line(commit(tmp_path, "newer"))
    assert "newer than local origin/main" in ahead and "OUTDATED" not in ahead
    unknown = line("c" * 40)
    assert "cannot be compared" in unknown and "same as" not in unknown


def test_freshness_without_a_main_line_is_unknown(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: boundary
    git(tmp_path, "init", "-q")
    _, out, _ = ask(monkeypatch, capsys, Store(family()), "tests", "G-1a-1", root=tmp_path)
    assert "cannot be compared" in _graph_line(out)


def test_unknown_record_none_declared_and_wrong_kind_are_three_outcomes(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: discrimination
    code, out, err = ask(monkeypatch, capsys, Store(family()), "tests", "G-9z", root=tmp_path)
    assert code == 1 and out == "" and "G-9z is not in the graph" in err

    code, out, err = ask(monkeypatch, capsys, Store(family()), "tests", "G-1b", root=tmp_path)
    assert code == 0 and err == "" and "None declared" in out and "not in the graph" not in out

    code, out, err = ask(monkeypatch, capsys, Store(family()), "tests", "shop_cart", root=tmp_path)
    assert code == 1 and out == "" and "Component" in err and "AcceptanceCriterion" in err


def test_a_parent_without_own_tests_points_to_its_tree(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: boundary
    _, out, _ = ask(monkeypatch, capsys, Store(family()), "tests", "G-1a", root=tmp_path)
    assert "None declared" in out and "tree G-1a" in out


def test_an_empty_component_points_to_its_twin_spelling(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: discrimination
    # Observed live: knowledge-management and knowledge_management are two components, one without decisions.
    rows = [*family(), record("shop-cart", "Component")]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "adrs", "shop-cart", root=tmp_path)
    assert "None declared" in out and "'shop_cart'" in out
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "adrs", "shop_cart", root=tmp_path)
    assert "ADR-007-carts" in out and "'shop-cart'" not in out


def test_partial_answer_is_marked_incomplete(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    tests = [f"tests/test_{n:03}.py" for n in range(130)]
    rows = [requirement("P-1", "L2", covered_by=tests)] + [record(path, "Test") for path in tests]
    code, out, _ = ask(monkeypatch, capsys, Store(rows), "tests", "P-1", root=tmp_path)
    assert code == 0 and "INCOMPLETE" in out

    children = [requirement(f"Q-1a-{n}", "L2", "Q-1a") for n in range(1, 61)]
    rows = [requirement("Q-1a", "L1", children=True), *children]
    code, out, _ = ask(monkeypatch, capsys, Store(rows), "tree", "Q-1a", root=tmp_path)
    assert code == 0 and "INCOMPLETE" in out


_OUTAGE = BackendUnavailable("backend unavailable: ServiceUnavailable: no route")


class _Down(Store):
    async def active(self, repository_id):
        raise _OUTAGE


@pytest.mark.parametrize(
    ("store", "settings", "cause", "step"),
    [
        (_Down(family()), None, "no route", "try again"),
        (Store(family()), {"LEAFCUTTER_NEO4J_PASSWORD": LEAK_MARKER}, "LEAFCUTTER_NEO4J_URI", ".env"),
        (Store(family(), published=False), None, "no published generation", "knowledge-sync"),
    ],
)
def test_no_answer_names_cause_and_next_step_without_credentials(
    monkeypatch, capsys, tmp_path, store, settings, cause, step
):
    # covers: KM-400g-2
    # angle: failure
    extra = {} if settings is None else {"settings": settings}
    code, out, err = ask(monkeypatch, capsys, store, "tree", "G-1", root=tmp_path, **extra)
    assert code == 2 and out == ""
    assert cause in err and step in err
    assert "Traceback" not in err and LEAK_MARKER not in out + err


def test_declared_tests_without_a_graph_record_are_still_named(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    # Observed live: UXP-602 declares three TypeScript tests and was answered with "None declared".
    web = ["web/a.test.ts::shows the record", "web/b.test.tsx", "T-1-i"]
    rows = [requirement("T-1", "L2", children=True, covered_by=web), requirement("T-1-i", "L3", "T-1")]
    code, out, _ = ask(monkeypatch, capsys, Store(rows), "tests", "T-1", root=tmp_path)
    assert code == 0 and "None declared" not in out
    lines = [line for line in out.splitlines() if line.startswith("  ")]
    assert [line.split()[0] for line in lines] == ["web/a.test.ts", "web/b.test.tsx"]
    assert all("not in the graph" in line for line in lines) and "2 found" in out


def test_settings_the_driver_refuses_are_no_answer(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    pytest.importorskip("neo4j")
    import knowledge.adapters.neo4j_backend as adapter

    real = adapter.Neo4jBackend
    for uri in ("http://localhost:7474", f"bolt://u:{LEAK_MARKER}@localhost:1", "bolt://localhost:1?policy=x"):
        settings = {**SETTINGS, "LEAFCUTTER_NEO4J_URI": uri}
        code, out, err = ask(monkeypatch, capsys, None, "tests", "G-1", root=tmp_path, settings=settings, backend=real)
        assert code == 2 and out == ""
        assert ".env" in err and "Traceback" not in err and LEAK_MARKER not in err


def test_a_decision_that_is_not_in_force_says_so(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: discrimination
    rows = [
        record("shop_cart", "Component"),
        record("ADR-1", "ADR", "First", components=["shop_cart"], _native_projection={"status": "accepted"}),
        record("ADR-2", "ADR", "Second", components=["shop_cart"], _native_projection={"status": "draft"}),
    ]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "adrs", "shop_cart", root=tmp_path)
    assert "  ADR-1 First" in out.splitlines() and "  ADR-2 [draft] Second" in out.splitlines()


def test_a_requirement_no_longer_in_force_says_so(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: discrimination
    rows = [requirement("S-1a", "L1", children=True), requirement("S-1a-1", "L2", "S-1a", status="superseded")]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "tree", "S-1a", root=tmp_path)
    assert "[L2, todo, superseded]" in out


def test_the_answer_names_the_repository_and_another_one_has_no_answer(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: discrimination
    _, out, _ = ask(monkeypatch, capsys, Store(family()), "tests", "G-1a-1", root=tmp_path)
    assert _graph_line(out).startswith("Graph: leafcutter at ")
    other = ("tests", "G-1a-1", "--repository-id", "my-shop")
    code, out, err = ask(monkeypatch, capsys, Store(family()), *other, root=tmp_path)
    assert code == 2 and out == "" and "my-shop" in err and "--repository-id" in err


def test_children_cut_by_the_response_size_are_reported(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    long = [f"tests/{'x' * 90}_{n}.py" for n in range(30)]
    rows = [requirement("C-1a", "L1", children=True)]
    rows += [requirement(f"C-1a-{n}", "L2", "C-1a", covered_by=long) for n in range(1, 46)]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "tree", "C-1a", root=tmp_path)
    assert "INCOMPLETE" in out


def test_children_that_are_announced_but_missing_are_reported(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    rows = [requirement("M-1a", "L1", children=True)]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "tree", "M-1a", root=tmp_path)
    assert "INCOMPLETE" in out and "None declared" not in out


def test_a_walk_stopped_by_its_time_limit_is_reported(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    monkeypatch.setattr(questions, "_TREE_SECONDS", -1)
    _, out, _ = ask(monkeypatch, capsys, Store(family()), "tree", "G-1", root=tmp_path)
    assert "INCOMPLETE" in out


def test_a_requirement_without_a_level_is_not_dropped(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-2
    # angle: failure
    rows = [requirement("N-1a", "L1", children=True), requirement("N-1a-1", None, "N-1a")]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "tree", "N-1a", root=tmp_path)
    assert "  N-1a-1 [todo]" in out


def test_many_dependents_are_fetched_in_parts(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: boundary
    # Observed live: TQ-500g-1 has more dependents than one response can hold.
    long = [f"tests/{'x' * 90}_{n}.py" for n in range(12)]
    rows = [requirement("D-1", "L2")]
    rows += [requirement(f"D-2-{n}", f"L{n % 4}", depends_on=["D-1"], covered_by=long) for n in range(1, 41)]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "dependents", "D-1", root=tmp_path)
    assert "40 found" in out and "INCOMPLETE" not in out


@pytest.mark.parametrize("ident", ["", "  ", "x" * 301])
def test_an_unusable_identity_is_not_blamed_on_the_settings(monkeypatch, capsys, tmp_path, ident):
    # covers: KM-400g-2
    # angle: boundary
    with pytest.raises(SystemExit) as stop:
        ask(monkeypatch, capsys, Store(family()), "tests", ident, root=tmp_path)
    err = capsys.readouterr().err
    assert stop.value.code == 2 and "record" in err and ".env" not in err
