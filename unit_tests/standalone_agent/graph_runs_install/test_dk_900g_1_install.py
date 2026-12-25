"""
MODULE: test_dk_900g_1_install
GOAL: DK-900g-1: what a normal build puts into an unrelated project for the graph runs.
BUSINESS CONTEXT: A run package or pin missing from an install shows only at the adopter.
ARCHITECTURE: Readers of one session build in "plant shop"; imports run under python -I.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from unit_tests.standalone_agent.graph_runs_install._support import (
    GRAPH_REQUIREMENTS,
    ROOT,
    declared_run_files,
    install_python,
    named_run_files,
    normalised,
    output_of,
    pins,
    run_build,
)

_RUN_FOLDERS = ("graphs", "persistence", "interaction", "observability")


def _snapshot(folder: Path) -> dict[str, bytes]:
    """Return every installed file's bytes (compiled caches left out)."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*") if path.is_file() and path.suffix != ".pyc"
    }


def test_normal_build_into_a_path_with_a_space_ships_the_run_packages(shop: Path) -> None:
    # covers: DK-900g-1
    # angle: reachability
    install = shop / ".leafcutter"
    assert " " in str(shop)
    missing = [name for name in declared_run_files() if not (install / name).is_file()]
    assert missing == [], f"the install lacks run files: {missing}"


@pytest.mark.parametrize("name", named_run_files())
def test_install_carries_importable_run_packages_with_no_developer_path(
    name: str, shop: Path,
) -> None:
    # covers: DK-900g-1
    # angle: criterion
    install = shop / ".leafcutter"
    module = name.removesuffix(".py").replace("/", ".")
    ran = install_python(install, f"import {module} as m; print(m.__file__)")
    assert ran.returncode == 0, f"{module} is not importable from the install: {ran.stderr}"
    assert Path(ran.stdout.strip()).resolve().is_relative_to(install.resolve())


def test_every_installed_run_module_imports_from_the_install(shop: Path) -> None:
    # covers: DK-900g-1
    # angle: deployed
    install = shop / ".leafcutter"
    modules = sorted(
        path.relative_to(install).with_suffix("").as_posix().replace("/", ".")
        for folder in _RUN_FOLDERS for path in (install / "kernel" / folder).rglob("*.py")
    )
    assert "kernel.persistence.run_store" in modules
    code = (
        "import importlib\n"
        f"for name in {modules!r}:\n"
        "    found = importlib.import_module(name).__file__\n"
        f"    assert found.startswith({str(install)!r}), found\n"
    )
    ran = install_python(install, f"exec({code!r})")
    assert ran.returncode == 0, ran.stderr[-2000:]


def test_graph_run_phase_writes_the_carried_files_and_a_second_build_is_byte_identical(
    shop: Path,
) -> None:
    # covers: DK-900g-1
    # angle: real_artifact
    kernel = shop / ".leafcutter" / "kernel"
    snapshots = [_snapshot(kernel)]
    built = run_build(ROOT, shop)  # the second build over the same target
    assert built.returncode == 0, output_of(built)[-3000:]
    snapshots.append(_snapshot(kernel))
    assert snapshots[0] == snapshots[1]
    assert [item.name for item in shop.parent.iterdir()] == ["plant shop"]
    assert not any(name.startswith(("scheduler/", "capabilities/", "service"))
                   for name in snapshots[0]), "scheduler-side code was carried"
    missing = [n for n in declared_run_files()
               if snapshots[0].get(n.removeprefix("kernel/")) != (ROOT / n).read_bytes()]
    assert missing == [], f"not carried byte for byte: {missing}"


def test_shipped_run_requirements_pin_the_tested_versions(shop: Path) -> None:
    # covers: DK-900g-1
    # angle: criterion
    install = shop / ".leafcutter"
    shipped = (install / Path(GRAPH_REQUIREMENTS).name).read_text("utf-8")
    base = (install / "requirements-standalone-agent.txt").read_text("utf-8")
    developed = pins((ROOT / "requirements-dev.txt").read_text("utf-8"))
    assert "-r requirements-standalone-agent.txt" in shipped
    assert not {"langgraph", "langgraph-checkpoint-sqlite"} & pins(base).keys()
    found = pins(shipped)
    for name, version in (("langgraph", "1.2.12"), ("langgraph-checkpoint-sqlite", "3.1.1")):
        assert developed.get(name) == version, f"requirements-dev.txt moved {name}"
        assert found.get(name) == version, f"shipped {name} pin is {found.get(name)}"


def test_shipped_requirements_list_neither_neo4j_nor_langfuse(shop: Path) -> None:
    # covers: DK-900g-1
    # angle: criterion
    install = shop / ".leafcutter"
    listed: set[str] = set()
    queue = [Path(GRAPH_REQUIREMENTS).name]
    while queue:
        for line in (install / queue.pop()).read_text("utf-8").splitlines():
            entry = line.split("#")[0].strip()
            if entry.startswith("-r "):
                queue.append(entry[3:].strip())
            elif entry:
                listed.add(normalised(entry.split("[")[0].split("=")[0].split(">")[0].strip()))
    assert {"langgraph", "pydantic"} <= listed, "the include was not followed"
    assert not {"neo4j", "langfuse"} & listed


def test_no_carried_file_embeds_a_build_machine_or_source_path(shop: Path) -> None:
    # covers: DK-900g-1
    # angle: criterion
    install = shop / ".leafcutter"
    carried = [p for p in (install / "kernel").rglob("*") if p.is_file() and p.suffix != ".pyc"]
    carried += list(install.glob("requirements-*.txt"))
    assert {"run_store.py", "run_states.json"} <= {path.name for path in carried}
    needles = set()
    for folder in (ROOT, shop.parent):
        needles |= {str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")}
    leaks = [(path.name, needle) for path in carried for needle in needles
             if needle.lower() in path.read_text("utf-8").lower()]
    assert leaks == []
