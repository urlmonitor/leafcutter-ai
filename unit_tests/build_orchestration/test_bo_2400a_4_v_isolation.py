"""
MODULE: unit_tests/build_orchestration/test_bo_2400a_4_v_isolation.py
GOAL: Tests for criterion BO-2400a-4-v: reading the error texts changes nothing
      the tests see and no verdict, and the texts carry neither a run's folders
      nor the environment.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from unit_tests.build_orchestration.test_bo_2400a_4_v import (
    AC,
    _green,
    _tree,
    verify_green_and_coverage,
    verify_red_baseline,
)
from unit_tests.build_orchestration._fast_lane_test_support import _write

import _fl_failure_plugin  # noqa: E402  (on sys.path through the imports above)
import _fl_failure_text  # noqa: E402

_BOTH = (verify_green_and_coverage, verify_red_baseline)


def _test(body: str, head: str = "") -> str:
    """One covering test with *body* as its lines, after *head*."""
    lines = "".join(f"    {line}\n" for line in body.splitlines())
    return f"{head}\n\ndef test_one():\n    # covers: {AC}\n{lines}"


def _same_with_and_without(tmp_path: Path, test_root: Path, check, seen: Path | None = None) -> dict:
    """Run *check* with and without the texts; the answers and what the tests saw agree."""
    answers, sights = [], []
    for run in (check, check.__wrapped__):
        answers.append(run(ac_ids=[AC], test_root=test_root, ac_root=tmp_path / "ac"))
        if seen is not None:
            sights.append(seen.read_text(encoding="utf-8"))
            seen.unlink()
    errors = answers[0].pop("errors", None)
    assert answers[0] == answers[1]
    assert not sights or sights[0] == sights[1], sights
    return {**answers[0], "errors": errors}


def test_the_tests_have_the_same_search_path_as_without_the_texts(tmp_path):
    # covers: BO-2400a-4-v
    # angle: failure
    seen = tmp_path / "seen.json"
    body = ("json.dump([sys.path, os.environ.get('PYTHONPATH')], "
            f"open({str(seen)!r}, 'w'))\nimport fast_lane")
    root = _tree(tmp_path, "g", {"test_a.py": _test(body, "import json, os, sys")})
    for check in _BOTH:
        _same_with_and_without(tmp_path, root, check, seen)


def test_a_test_gets_the_workspace_copy_of_the_module_it_imports(tmp_path):
    # covers: BO-2400a-4-v
    # angle: failure
    body = ("sys.path.insert(0, str(pathlib.Path(__file__).parent / 'mine'))\n"
            "import _fl_failure_text\n"
            "assert _fl_failure_text.WHO == 'workspace'")
    root = _tree(tmp_path, "g", {"test_a.py": _test(body, "import pathlib, sys"),
                                 "mine/_fl_failure_text.py": "WHO = 'workspace'\n"})
    assert _same_with_and_without(tmp_path, root, verify_green_and_coverage)["green"] is True


def test_an_interpreter_that_cannot_load_the_plugin_gives_the_same_answer(tmp_path):
    # covers: BO-2400a-4-v
    # angle: failure
    count = tmp_path / "count"
    body = f"open({str(count)!r}, 'a').write('x')\nassert False, 'nope'"
    root = _tree(tmp_path, "g", {"test_a.py": _test(body)})
    command = f'"{Path(sys.executable).as_posix()}" -E'
    _write(root.parent / ".claude" / "skills_config.json",
           json.dumps({"testing_context": {"python_command": command}}))
    for check in _BOTH:
        answers, runs = [], []
        for run in (check, check.__wrapped__):
            answers.append(run(ac_ids=[AC], test_root=root, ac_root=tmp_path / "ac"))
            runs.append(count.read_text() if count.exists() else "")
            count.unlink(missing_ok=True)
        assert answers[0] == answers[1]
        # the red check's own plugin needs PYTHONPATH as well, so under -E it runs no test at all
        assert runs == (["x", "x"] if check is verify_green_and_coverage else ["", ""])


def test_environment_the_conftest_sets_itself_is_kept(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: failure
    monkeypatch.delenv("PYTHONPATH", raising=False)
    conftest = ("import os\nos.environ['PYTEST_ADDOPTS'] = '-p no:randomly'\n"
                "os.environ['PYTHONPATH'] = 'mine'\n")
    body = ("assert os.environ.get('PYTEST_ADDOPTS') == '-p no:randomly'\n"
            "assert os.environ.get('PYTHONPATH') == 'mine'")
    root = _tree(tmp_path, "g", {"test_a.py": _test(body, "import os"), "conftest.py": conftest})
    assert _same_with_and_without(tmp_path, root, verify_green_and_coverage)["green"] is True


def test_environment_a_plugin_sets_before_ours_loads_is_kept(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    # a plugin named in the ini file is imported before ours
    plugin = ("import os\nos.environ['PYTHONPATH'] = 'mine'\n"
              "os.environ['PYTEST_ADDOPTS'] = os.environ.get('PYTEST_ADDOPTS', '') + ' -p no:randomly'\n")
    body = ("assert os.environ['PYTEST_ADDOPTS'].split() == ['-p', 'no:randomly']\n"
            "assert os.environ['PYTHONPATH'] == 'mine'")
    root = _tree(tmp_path, "g", {"test_a.py": _test(body, "import os"), "own_plugin.py": plugin,
                                 "pytest.ini": "[pytest]\naddopts = -p own_plugin\n"})
    assert _same_with_and_without(tmp_path, root, verify_green_and_coverage)["green"] is True


def test_a_copy_of_the_environment_taken_by_the_conftest_has_no_plugin(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    seen = tmp_path / "seen.json"
    conftest = "import os\nENV = dict(os.environ)\n"
    body = ("json.dump({k: v for k, v in conftest.ENV.items() if k.startswith(('PYTEST_ADD', "
            f"'PYTHONPATH', 'FL_'))}}, open({str(seen)!r}, 'w'), sort_keys=True)")
    root = _tree(tmp_path, "g", {"test_a.py": _test(body, "import conftest, json"),
                                 "conftest.py": conftest})
    _same_with_and_without(tmp_path, root, verify_green_and_coverage, seen)


def _signature(tmp_path: Path, name: str, body: str, head: str = "import os, tempfile") -> str:
    answer = _green(tmp_path, _tree(tmp_path, name, {"test_a.py": _test(body, head)}))
    return answer["errors"][0]["signature"]


def test_an_unquoted_scratch_path_with_a_space_gives_one_signature(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: boundary
    scratch = tmp_path / "John Doe"
    scratch.mkdir()
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(scratch))
    body = "raise OSError('cannot open ' + tempfile.mkdtemp() + ' now')"
    one = _signature(tmp_path, "one", body)
    assert one == _signature(tmp_path, "two", body)
    assert one.endswith("cannot open <path> now"), one


def test_two_url_routes_have_two_signatures(tmp_path):
    # covers: BO-2400a-4-v
    # angle: discrimination
    for form in ("no route {!r} found", "GET {} failed"):
        users, health = (
            _signature(tmp_path, f"{form[:3]}{n}", f"raise ValueError({form.format(route)!r})")
            for n, route in enumerate(("/api/users", "/health"))
        )
        assert users != health and "/health" in health, (users, health)


def test_the_environment_is_not_copied_into_the_error(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: boundary
    monkeypatch.setenv("AAA_MARK", "not-for-the-run-store")
    for name, body in (("has", "assert 'FL_NOPE' in os.environ"),
                       ("equal", "assert os.environ == {}")):
        answer = _green(tmp_path, _tree(tmp_path, name, {"test_a.py": _test(body, "import os")}))
        error = answer["errors"][0]
        assert "environ({" in error["error"], error
        assert "not-for-the-run-store" not in error["error"] + error["signature"], error


def test_an_environ_printout_is_cut_and_every_other_line_stays(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: criterion
    monkeypatch.setenv("AAA_MARK", "not-for-the-run-store")
    for name, body, reason in (
        ("msg", "assert os.environ.get('FL_NOPE') == 'x', 'setting not applied'", "setting not applied"),
        ("own", r"raise ValueError(f'bad env {os.environ!r}\nline2: the real reason is X')",
         "line2: the real reason is X"),
        ("first", "raise ValueError(f'env {os.environ!r} lacks DATABASE_URL')", "lacks DATABASE_URL"),
    ):
        answer = _green(tmp_path, _tree(tmp_path, name, {"test_a.py": _test(body, "import os")}))
        error = answer["errors"][0]["error"]
        assert reason in error, error
        assert "not-for-the-run-store" not in error, error


def test_a_known_folder_inside_another_path_is_not_masked():
    # covers: BO-2400a-4-v
    # angle: discrimination
    folders = ["/root", "/app", "/tmp"]
    for one, two in (("missing data/tmp/a.json", "missing data/tmp/b.json"),
                     ("no module at src/app/models.py", "no module at src/app/views.py")):
        assert _fl_failure_plugin._mask(one, folders) != _fl_failure_plugin._mask(two, folders)
    assert _fl_failure_plugin._mask("cannot read '/app/a b/x' now", folders) == "cannot read <path> now"


def test_a_check_without_a_failure_prints_no_message(tmp_path, capsys):
    # covers: BO-2400a-4-v
    # angle: boundary
    assert _green(tmp_path, _tree(tmp_path, "g", {"test_a.py": _test("pass")}))["green"] is True
    assert "fl-failure-text" not in capsys.readouterr().err


def test_the_load_check_ends_at_its_limit_when_the_command_starts_a_grandchild(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: failure
    root = _tree(tmp_path, "g", {})
    launcher = tmp_path / "launch.py"
    _write(launcher, "import subprocess, sys\n"
           "subprocess.call([sys.executable, '-c', 'import time; time.sleep(30)'])\n")
    command = f'"{Path(sys.executable).as_posix()}" "{launcher.as_posix()}"'
    _write(root.parent / ".claude" / "skills_config.json",
           json.dumps({"testing_context": {"python_command": command}}))
    monkeypatch.setattr(_fl_failure_text, "_LOAD_TIMEOUT_SECONDS", 3)
    started = time.monotonic()
    assert _fl_failure_text._can_load("os", root) is False
    assert time.monotonic() - started < 15


def _many(tmp_path: Path, name: str, count: int) -> list[dict]:
    """The errors of *count* failing tests with a long first and second line."""
    head = "def fail():\n    raise ValueError('x' * 300 + chr(10) + 'd' * 900)\n"
    tests = "".join(f"\n\ndef test_{i}():\n    # covers: {AC}\n    fail()\n" for i in range(count))
    return _green(tmp_path, _tree(tmp_path, name, {"test_a.py": head + tests}))["errors"]


def test_the_texts_of_many_failures_stay_within_one_size_budget(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    few, many = _many(tmp_path, "few", 2), _many(tmp_path, "many", 30)
    assert [len(e["error"]) for e in few] == [600, 600]
    assert len(many) == 30 and len(json.dumps(many)) < 20_000, len(json.dumps(many))
    assert all(150 <= len(e["error"]) < 600 for e in many), [len(e["error"]) for e in many]
    assert all(e["test_line"] and e["raised_at"] for e in many)
    assert many[0]["signature"] == few[0]["signature"] and "x" * 300 in many[0]["signature"]
