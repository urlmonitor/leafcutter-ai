"""DK-900d-3: a draft shown as changes can be rebuilt from the stored file and the changes alone.

The rebuild below reads only what the revising step is sent. It is run on this repository's own
datasets, flows, mockups and requirement records."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from kernel.graphs.planning import author_steps
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

TRUTH = sup.ROOT / "docs" / "product-truth"
FILES = sorted(path for pattern in ("mock-data/**/*.mock.json", "flows/**/*.flow.json",
                                    "mockups/**/*.mockup.json") for path in TRUTH.glob(pattern))
_AS_CHANGES = "(changes against the stored file of this name"


def _same(left: Any, right: Any) -> bool:
    """Equal as JSON: 1, 1.0 and true differ, the order of an object's keys does not."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def _child(node: Any, segment: Any) -> Any:
    """The key or position of ``node`` that one segment of a path names, without doubt."""
    if isinstance(segment, dict):
        found = [at for at, entry in enumerate(node) if _same(entry["id"], segment["id"])]
        assert len(found) == 1, f"{segment} names {len(found)} entries"
        return found[0]
    return segment


def _apply(data: Any, operation: dict[str, Any]) -> None:
    (verb,) = [key for key in ("change", "add key", "remove", "append to", "order of")
               if key in operation]
    path = operation[verb]
    walked = path if verb in ("append to", "order of") else path[:-1]
    for segment in walked:
        data = data[_child(data, segment)]
    if verb == "append to":
        data.append(operation["value"])
    elif verb == "order of":
        ids = operation["ids"]
        assert len(ids) == len(data)
        data[:] = [data[_child(data, {"id": item})] for item in ids]
    elif verb == "add key":
        assert path[-1] not in data
        data[path[-1]] = operation["value"]
    else:
        at = _child(data, path[-1])
        assert _same(data[at], operation["old"]), operation
        if verb == "remove":
            del data[at]
        else:
            data[at] = operation["new"]


def rebuild(stored: str, block: str) -> Any:
    """The draft as a reader of the block gets it from the stored file."""
    header, _, body = block.partition("\n")
    if _AS_CHANGES not in header:
        return json.loads(body)
    data = json.loads(stored)
    for line in body.split("\n"):
        _apply(data, json.loads(line))
    return data


def _lists(node: Any) -> list[list[Any]]:
    """Every list of at least three objects, outermost first."""
    found = []
    if isinstance(node, list) and len(node) > 2 and all(isinstance(item, dict) for item in node):
        found.append(node)
    for item in (node.values() if isinstance(node, dict) else node if isinstance(node, list) else []):
        found.extend(_lists(item))
    return found


def _values(node: Any) -> list[tuple[Any, Any]]:
    """Every (container, key) that holds a plain value other than an id."""
    pairs = list(node.items()) if isinstance(node, dict) else (
        list(enumerate(node)) if isinstance(node, list) else [])
    found = []
    for key, value in pairs:
        if isinstance(value, (dict, list)):
            found.extend(_values(value))
        elif key != "id":
            found.append((node, key))
    return found


def _entry(data: Any, at: int) -> tuple[list[Any], int]:
    lists = _lists(data)
    assert lists, "the file holds no list of objects"
    found = lists[at % len(lists)]
    return found, at % len(found)


def _value(data: Any, at: int) -> None:
    container, key = _values(data)[at]
    container[key] = f"CHANGED {at}"


def _type(data: Any, at: int) -> None:
    container, key = _values(data)[at]
    container[key] = True if container[key] == 1 else 1


def _added(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    found.insert(index, {**copy.deepcopy(found[index]), "id": f"new-{at}"})


def _repeated(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    found.append(copy.deepcopy(found[index]))


def _removed(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    del found[index]


def _renamed(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    key = next(name for name in found[index] if name != "id")
    found[index][f"{key}_renamed"] = found[index].pop(key)


def _new_id(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    found[index]["id"] = f"renamed-{at}"


def _reordered(data: Any, at: int) -> None:
    found, index = _entry(data, at)
    found.reverse()
    found[index % len(found)]["note"] = "moved and changed"


def _twins(data: Any, at: int) -> None:
    """Two entries alike but for their id, and one value of the second changes."""
    found, index = _entry(data, at)
    twin = {**copy.deepcopy(found[index]), "id": "twin"}
    found.append(twin)
    twin["note"] = "only the twin"


CHANGES = (_value, _type, _added, _repeated, _removed, _renamed, _new_id, _reordered, _twins)


def _block(stored: str, drafted: Any) -> str:
    return author_steps._json_changes(
        "x.json", stored, json.dumps(drafted, ensure_ascii=False, indent=2))


@pytest.mark.parametrize("change", CHANGES, ids=lambda change: change.__name__.strip("_"))
def test_every_change_to_a_real_file_is_rebuilt_from_what_is_sent(change):
    # covers: DK-900d-3
    # angle: discrimination
    assert len(FILES) > 20
    as_changes = tried = 0
    for path in FILES:
        stored = path.read_text(encoding="utf-8")
        data = json.loads(stored)
        for at in range(5):
            if not (_values(data) if change in (_value, _type) else _lists(data)):
                continue
            drafted = copy.deepcopy(data)
            change(drafted, at)
            block = _block(stored, drafted)
            tried += 1
            as_changes += _AS_CHANGES in block
            assert _same(rebuild(stored, block), drafted), (path.name, at, block[:600])
    assert as_changes > tried // 2, (as_changes, tried)


@pytest.mark.parametrize(("stored", "drafted"), [
    ('{"a": [{"id": "x", "v": 1}, {"id": "x", "v": 2}]}',
     {"a": [{"id": "x", "v": 1}, {"id": "x", "v": 3}]}),
    ('{"a": [{"v": 1}, {"v": 1}, {"v": 2}]}', {"a": [{"v": 1}, {"v": 2}]}),
    ('{"a": [1, 2, 1, 2]}', {"a": [2, 1, 2]}),
    ('{"a": 1, "a": 2}', {"a": 3}),
    ('{"a": [{"id": 1, "v": 0}, {"id": "1", "v": 0}]}',
     {"a": [{"id": "1", "v": 5}, {"id": 1, "v": 0}]}),
], ids=["ids-not-unique", "no-ids-and-shorter", "plain-values", "key-twice", "ids-of-two-types"])
def test_a_file_whose_entries_cannot_be_told_apart_is_still_rebuilt(stored, drafted):
    # covers: DK-900d-3
    # angle: boundary
    filler = "f" * 600  # long enough that the changes, not the whole file, are the shorter form
    stored = stored.replace("{", '{"filler": "%s", ' % filler, 1)
    drafted = {"filler": filler, **drafted}

    block = _block(stored, drafted)

    assert _same(rebuild(stored, block), drafted), block
    if '"a": 1, "a": 2' in stored:
        assert _AS_CHANGES not in block, "which of the two values is meant cannot be said"


def _records() -> list[Path]:
    found = sorted((sup.ROOT / "docs" / "acceptance-criteria").rglob("DK-900*.yaml"))
    assert len(found) > 20
    return found


def _rebuilt_record(stored: str, block: str) -> Any:
    header, _, body = block.partition("\n")
    if "only the fields that differ" not in header:
        return yaml.safe_load(body)
    data = {**yaml.safe_load(stored), **yaml.safe_load(body)}
    _, found, names = header.partition("; removed: ")
    for name in names.removesuffix(")").split(", ") if found else []:
        del data[name]
    return data


def test_every_change_to_a_real_record_is_rebuilt_from_what_is_sent():
    # covers: DK-900d-3
    # angle: discrimination
    for number, path in enumerate(_records()):
        stored = path.read_text(encoding="utf-8")
        drafted = yaml.safe_load(stored)
        fields = [name for name in drafted if name != "id"]
        first, second, third = (fields[(number + step) % len(fields)] for step in (0, 1, 2))
        drafted[first] = "CHANGED"
        del drafted[second]
        drafted[f"{third}_renamed"] = drafted.pop(third)
        drafted["added"] = [{"id": 1}, {"id": 1}]
        block = author_steps._record_changes(
            "x.yaml", stored, yaml.safe_dump(drafted, sort_keys=False, allow_unicode=True))

        assert "removed: " in block.split("\n")[0]
        assert _rebuilt_record(stored, block) == drafted, (path.name, block[:600])


def test_a_field_that_changes_only_its_type_is_shown():
    # covers: DK-900d-3
    # angle: boundary
    block = author_steps._record_changes("x.yaml", "id: X\nn: 1\n", "id: X\nn: true\n")

    assert _rebuilt_record("id: X\nn: 1\n", block)["n"] is True
