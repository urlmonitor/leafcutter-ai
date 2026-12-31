"""KM-400g-1: one short command answers a relationship question in readable lines."""

import logging

import pytest

from tests.knowledge._km_400g_support import SHA, Store, ask, family, identities, record, requirement


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (("tests", "G-1a-1"), ["tests/test_one.py", "tests/test_two.py"]),
        (("adrs", "shop_cart"), ["ADR-007-carts"]),
        (("adrs", "shop-cart"), ["ADR-007-carts"]),
        (("dependents", "G-1a-1"), ["G-1a-1-i", "G-2"]),
        (("tree", "G-1a"), ["G-1a-1", "G-1a-1-i"]),
    ],
)
def test_each_question_prints_only_its_own_relationship(monkeypatch, capsys, tmp_path, argv, expected):
    # covers: KM-400g-1
    # angle: criterion
    store = Store(family())
    code, out, err = ask(monkeypatch, capsys, store, *argv, root=tmp_path)
    assert (code, err) == (0, "")
    assert identities(out, store) == expected
    assert not out.lstrip().startswith("{"), "the answer is JSON, not readable lines"
    assert store.closed


def test_requirements_and_decisions_show_what_a_reader_needs(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: criterion
    _, tree, _ = ask(monkeypatch, capsys, Store(family()), "tree", "G-1a", root=tmp_path)
    line = next(row for row in tree.splitlines() if row.split()[:1] == ["G-1a-1"])
    assert "L2" in line and "done" in line and "Title of G-1a-1" in line
    _, adrs, _ = ask(monkeypatch, capsys, Store(family()), "adrs", "shop_cart", root=tmp_path)
    assert "ADR-007: Carts are immutable" in adrs


def test_tree_reaches_the_third_level_below_a_goal(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: boundary
    store = Store(family())
    code, out, _ = ask(monkeypatch, capsys, store, "tree", "G-1", root=tmp_path)
    assert code == 0
    assert identities(out, store) == ["G-1a", "G-1a-1", "G-1a-1-i", "G-1b"]
    indent = {row.split()[0]: len(row) - len(row.lstrip()) for row in out.splitlines() if row.strip()}
    assert indent["G-1a"] == indent["G-1b"] < indent["G-1a-1"] < indent["G-1a-1-i"]
    assert "INCOMPLETE" not in out


def test_wide_tree_is_not_cut_by_the_response_budget(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: boundary
    many = ["tests/a_rather_long_test_module_name_%02d.py" % n for n in range(20)]
    rows = [requirement("W-1a", "L1", children=True)]
    for n in range(1, 13):
        rows.append(requirement(f"W-1a-{n}", "L2", "W-1a", children=True, covered_by=many))
        rows += [requirement(f"W-1a-{n}-{r}", "L3", f"W-1a-{n}", covered_by=many) for r in ("i", "ii", "iii", "iv")]
    store = Store(rows)
    code, out, _ = ask(monkeypatch, capsys, store, "tree", "W-1a", root=tmp_path)
    assert code == 0
    assert set(identities(out, store)) == {row["canonical_id"] for row in rows} - {"W-1a"}
    assert "INCOMPLETE" not in out


def test_later_requests_stay_on_the_first_revision(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: discrimination
    def publish_new_generation(store):
        store.sha = "b" * 40

    store = Store(family(), on_query=publish_new_generation)
    code, out, _ = ask(monkeypatch, capsys, store, "tree", "G-1", root=tmp_path)
    assert code == 0
    assert {generation for _, generation in store.queries} == {"g-" + SHA[:8]}
    assert SHA[:9] in out and "b" * 9 not in out


def test_driver_remarks_do_not_reach_the_reader(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: failure
    # Observed live: the driver logs two remarks of about 1,500 characters per question.
    driver = logging.getLogger("neo4j.notifications")
    monkeypatch.setattr(driver, "handlers", [])
    monkeypatch.setattr(logging.getLogger(), "handlers", [])  # as in a shell, where nothing configures logging
    store = Store(family(), on_query=lambda _: driver.warning("feature deprecated"))
    code, out, err = ask(monkeypatch, capsys, store, "tests", "G-1a-1", root=tmp_path)
    assert (code, err) == (0, "") and "deprecated" not in out


def test_a_test_file_is_named_once(monkeypatch, capsys, tmp_path):
    # covers: KM-400g-1
    # angle: criterion
    rows = [requirement("T-1", "L2", covered_by=["tests/test_one.py"]), record("tests/test_one.py", "Test", "test_one.py")]
    _, out, _ = ask(monkeypatch, capsys, Store(rows), "tests", "T-1", root=tmp_path)
    assert "  tests/test_one.py" in out.splitlines()
