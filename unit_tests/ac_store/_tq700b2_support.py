"""Shared support for the TQ-700b-2 / TQ-700b-2-i tests of the comparability check.

Contract pinned here (the coder must build exactly this):

* ``_rt_compare.compare_runs(base, current)`` first judges comparability on the two answers' own
  facts: resolved ``interpreter`` (path and version, never ``interpreter_source``), ``strict``,
  the requested selection (the SET of ``scope["requested"]`` ids, order never matters) and the
  layout state (``layout == "refused"`` on either side, or ``prepared_copy`` set on exactly one
  side; fresh versus rebuilt never matters).
* When any fact differs the answer is ``comparable`` False, ``outcome`` "error", ``reason``
  "runs_not_comparable", ``tests`` empty, and ``differing`` lists EVERY differing fact as
  ``{"fact": "interpreter" | "strict" | "selection" | "layout", "base": ..., "current": ...}``.
  For "selection" the ids requested in only one run appear in base/current (the extra id is in
  the side that requested it).
* The deployed step ``run_tests.py`` accepts ``--base-answer FILE`` (a recorded base run answer,
  one JSON object) beside ``--compare-base REF``; the base run the step makes itself under
  ``--compare-base`` uses the CURRENT workspace's resolved interpreter and strict setting, never
  an interpreter found in the base checkout.
"""

from __future__ import annotations

import copy
import json
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _tq700b1_support as B  # noqa: E402
import _tq700g1_support as G  # noqa: E402

FILE = "tests/test_cmp.py"
IDS = {n: f"{FILE}::test_{n}" for n in ("t1", "t2", "t3", "t4")}
ALL_PASS = "".join(f"def test_{n}():\n    assert True\n\n\n" for n in ("t1", "t2", "t3", "t4"))
OTHER_INTERPRETER = {"path": "/opt/other/py311/bin/python", "version": "3.11.9"}


def one_test_each(template: dict, names=("t1", "t2")) -> dict:
    """A derived passing run answer holding one entry per name in *names*."""
    return B.derive(template, [B.entry(IDS[n], "passed") for n in names])


def with_facts(answer: dict, *, interpreter=None, source=None, strict=None, requested=None,
               layout=None, prepared_copy="keep") -> dict:
    """A copy of *answer* with the named run facts replaced; everything else untouched."""
    out = copy.deepcopy(answer)
    if interpreter is not None:
        out["interpreter"] = dict(interpreter)
    if source is not None:
        out["interpreter_source"] = source
    if strict is not None:
        out["strict"] = strict
    if requested is not None:
        out["scope"] = {**(out.get("scope") or {}), "requested": list(requested)}
    if layout is not None:
        out["layout"] = layout
    if prepared_copy != "keep":
        out["prepared_copy"] = prepared_copy
    return out


def differing_by_fact(result: dict) -> dict:
    """``differing`` keyed by fact name; fails when a fact is named twice."""
    out: dict = {}
    for item in result["differing"]:
        assert item["fact"] not in out, f"fact named twice: {item['fact']}"
        out[item["fact"]] = item
    return out


def assert_refused(result: dict, facts: set[str]) -> dict:
    """Assert a runs_not_comparable refusal naming exactly *facts*; return differing by fact."""
    assert result["comparable"] is False, result.get("differing")
    assert result["outcome"] == "error"
    assert result["reason"] == "runs_not_comparable", result["reason"]
    assert result["tests"] == []
    named = differing_by_fact(result)
    assert set(named) == facts, sorted(named)
    return named


def workspace_with_venv(root: Path, base_files: dict[str, str], current_files: dict[str, str]) -> str:
    """A git project (base commit, then current commit) whose workspace has its own .venv.

    The .venv is made AFTER the commits, so it is not part of the base ref: the base checkout has
    no .venv of its own. Its interpreter is a wrapper script that execs this process's Python
    (a plain symlink would lose the venv's site-packages), so its path differs from
    ``sys.executable``. Returns the base commit sha.
    """
    sha = B.git_project(root, base_files, current_files)
    python = root / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(python.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return sha


def write_recorded(path: Path, answer: dict) -> Path:
    """Record *answer* with the real serializer (json.dump), as a base answer file."""
    path.write_text(json.dumps(answer), encoding="utf-8")
    return path


def step_with_base_answer(layout: Path, root: Path, recorded: Path, *paths: str):
    """Run the deployed step for *paths* against a recorded base answer; (answer, status)."""
    proc = G.run_step(layout, ["--test-root", str(root), "--paths", *paths,
                               "--base-answer", str(recorded)])
    return G.one_object(proc), proc.returncode


def real_environ_python() -> str:
    return os.fspath(sys.executable)
