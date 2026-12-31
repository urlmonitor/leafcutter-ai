"""
MODULE: unit_tests/build_orchestration/test_bo_2500e_8_real_compiler.py
GOAL: The green check's type check with the real TypeScript compiler, on the project shapes a
    stand-in cannot prove: a tsconfig.json that only refers to others, and "composite": true.

AC: docs/acceptance-criteria/build-orchestration/BO-2500-mechanical-done-proof/BO-2500e-8.yaml

REAL ARTIFACTS: TypeScript of leafcutter-web's node_modules, or of the node_modules folder named
in LEAFCUTTER_TEST_NODE_MODULES. The tests are skipped where neither is there.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import unit_tests.build_orchestration._tq500f3i_fixtures as fx
from unit_tests.build_orchestration.test_bo_2500e_8_type_check import AC_ID, _check

_MODULES = Path(os.environ.get("LEAFCUTTER_TEST_NODE_MODULES") or fx.REPO_ROOT / "leafcutter-web" / "node_modules")
_TSC = _MODULES / "typescript" / "bin" / "tsc"
pytestmark = pytest.mark.skipif(not _TSC.is_file(), reason=f"the real TypeScript compiler is not installed: {_TSC}")

_OPTIONS = {"strict": True, "module": "esnext", "moduleResolution": "bundler", "types": [], "skipLibCheck": True}
_NODE = {"compilerOptions": {**_OPTIONS, "composite": True}, "include": ["vite.config.ts"]}
_REFERENCES = {"files": [], "references": [{"path": "./tsconfig.app.json"}, {"path": "./tsconfig.node.json"}]}
_SHAPES: dict[str, dict[str, dict]] = {
    "references only": {
        "tsconfig.json": _REFERENCES,
        "tsconfig.app.json": {"compilerOptions": {**_OPTIONS, "noEmit": True, "tsBuildInfoFile": "./app.tsbuildinfo"},
                              "include": ["src"]},
        "tsconfig.node.json": _NODE,
    },
    "own files and a reference": {
        "tsconfig.json": {"compilerOptions": _OPTIONS, "include": ["src"], "references": [{"path": "./tsconfig.node.json"}]},
        "tsconfig.node.json": _NODE,
    },
    **{f"composite {option}".strip(): {"tsconfig.json": {
        "compilerOptions": {**_OPTIONS, "composite": True, **({option: True} if option else {})}, "include": ["src"]}}
       for option in ("", "declarationMap", "emitDeclarationOnly")},
}


def _site(root: Path, configs: dict[str, dict], source: str) -> Path:
    """A web project with *configs* whose installed compiler is the real one."""
    site = root / "site"
    for name, config in configs.items():
        fx.write(site / name, json.dumps(config))
    fx.write(site / "package.json", '{"name":"site"}')
    fx.write(site / "vite.config.ts", "export default 1;\n")
    fx.write(site / "src" / "a.ts", source)
    fx.write(site / "src" / "a.test.ts", f"// covers: {AC_ID}\nexport {{}};\n")
    fx.write(site / "node_modules" / "typescript" / "bin" / "tsc", f"require({json.dumps(str(_TSC))});\n")
    fx.write_ac_yaml(root / "acs", AC_ID, [{"name": "t"}])
    return site


@pytest.mark.parametrize("shape", list(_SHAPES))
def test_every_shape_is_green_without_and_red_with_a_type_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str,
):
    # covers: BO-2500e-8
    # angle: discrimination
    # must_catch: check only the tsconfig.json itself; leave out --composite false; leave out --declarationMap false
    site = _site(tmp_path, _SHAPES[shape], "export const x: number = 1;\n")
    before = sorted(site.rglob("*"))
    clean = _check(tmp_path, monkeypatch)
    assert clean["green"] is True and clean["type_errors"] == [], clean
    fx.write(site / "src" / "a.ts", 'export const x: number = "a";\n')
    broken = _check(tmp_path, monkeypatch)
    assert broken["green"] is False, broken
    assert len(broken["type_errors"]) == 1 and "src/a.ts(1,14): error TS2322" in broken["type_errors"][0], broken
    assert sorted(site.rglob("*")) == before  # neither check wrote a file


def test_a_type_error_in_a_second_referenced_project_is_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # covers: BO-2500e-8
    # angle: boundary
    # must_catch: check only the first referenced project
    site = _site(tmp_path, _SHAPES["references only"], "export const x: number = 1;\n")
    fx.write(site / "vite.config.ts", 'const port: number = "a";\nexport default port;\n')
    answer = _check(tmp_path, monkeypatch)
    assert answer["green"] is False and "vite.config.ts(1,7): error TS2322" in answer["type_errors"][0], answer


@pytest.mark.parametrize(("include", "second_package", "unchecked"), [
    (["scripts"], False, "site"), (["scripts", "site"], False, None), (["scripts", "site"], True, "web2"),
])
def test_a_package_its_tsconfig_does_not_list_is_not_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, include: list[str], second_package: bool, unchecked: str | None,
):
    # covers: BO-2500e-8
    # angle: failure
    # must_catch: call a check of other files clean; look at the first package of a shared tsconfig.json only
    source = 'export const x: number = "a";\n' if unchecked == "site" else "export const x: number = 1;\n"
    site = _site(tmp_path, {}, source)
    (tmp_path / ".git").mkdir()
    fx.write(tmp_path / "tsconfig.json", json.dumps({"compilerOptions": _OPTIONS, "include": include}))
    fx.write(tmp_path / "scripts" / "s.ts", "export const y = 1;\n")
    if second_package:
        fx.write(tmp_path / "web2" / "package.json", '{"name":"web2"}')
        fx.write(tmp_path / "web2" / "a.test.ts", f'// covers: {AC_ID}\nexport const x: number = "a";\n')
    answer = _check(tmp_path, monkeypatch)
    if unchecked is None:
        assert answer["green"] is True and answer["type_errors"] == [], answer
        return
    assert answer["green"] is False and len(answer["type_errors"]) == 1, answer
    assert f"checked nothing in {(site.parent / unchecked).resolve()}:" in answer["type_errors"][0], answer


@pytest.mark.parametrize(("configs", "named"), [
    ({"tsconfig.json": {"files": [], "references": [{"path": "./tsconfig.b.json"}]},
      "tsconfig.b.json": {"files": [], "references": [{"path": "./tsconfig.json"}]}}, "checked nothing"),
    ({"tsconfig.json": {"files": [], "references": [{"path": "./gone"}]}}, "gone"),
])
def test_a_check_that_checked_nothing_is_not_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configs: dict[str, dict], named: str,
):
    # covers: BO-2500e-8
    # angle: failure
    # must_catch: take a check of no file for a clean one
    _site(tmp_path, configs, "export const x: number = 1;\n")
    answer = _check(tmp_path, monkeypatch)
    assert answer["green"] is False and named in answer["type_errors"][0], answer
