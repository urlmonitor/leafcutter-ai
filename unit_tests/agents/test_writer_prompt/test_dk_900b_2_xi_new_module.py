"""DK-900b-2-xi: the guide's own way to test a missing module is taken by the real red check.

The example is read from templates/agents/test-writer.md and run in a throwaway repository, so the
guide cannot teach a red that the check refuses. No model is called.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import unit_tests.build_orchestration._tq500f3i_fixtures as fx
from unit_tests.ac_driven_dev.test_designer_prompt import _file_findings_prompt_support as S

sys.path.insert(0, str(fx.GATE_SCRIPT.parent))

from fast_lane import verify_red_baseline  # noqa: E402

AC = "TQ-93301b-1"
GUIDED = "test_sold_out_is_shown"
PLAIN = "test_plain_import"


def _guide() -> str:
    """The part of the test writer's guide on code that does not exist yet."""
    text = S.template("test-writer")
    return text[text.index("the production code does not exist yet"):]


def _example() -> str:
    """The guide's example as a test file, with a second test that only imports the module."""
    found = re.search(r"```python\n(.*?)```", _guide(), re.DOTALL)
    assert found, "the guide shows no example"
    code = "\n".join(line.removeprefix("   ") for line in found.group(1).splitlines())
    assert f"def {GUIDED}():\n" in code, "the example has no such test"
    code = code.replace(f"def {GUIDED}():\n", f"def {GUIDED}():\n    # covers: {AC}\n")
    return (f"from pathlib import Path\n\n{code}\n\n\ndef {PLAIN}():\n    # covers: {AC}\n"
            "    from shop import badge\n    assert badge.availability(0) == 'sold out'\n")


def _project(tmp_path: Path) -> Path:
    work, _ = fx.make_worktree(tmp_path)
    test = work / "tests" / "shop" / "test_badge.py"
    test.parent.mkdir(parents=True)
    test.write_text(_example(), encoding="utf-8")
    return work


def _verdict(tmp_path: Path) -> dict:
    work = _project(tmp_path)
    store = tmp_path / "store"
    fx.write_ac_yaml(store, AC, [
        {"name": name, "angle": "discrimination", "must_catch": ["say in stock"]}
        for name in (GUIDED, PLAIN)])
    return verify_red_baseline(ac_ids=[AC], test_root=work / "tests", ac_root=store)


def test_the_red_of_the_guides_example_is_accepted(tmp_path):
    # covers: DK-900b-2-xi
    # angle: discrimination
    verdict = _verdict(tmp_path)

    assert fx.names(verdict.get("red")) == {GUIDED}, verdict


def test_a_plain_import_is_still_refused(tmp_path):
    # covers: DK-900b-2-xi
    # angle: failure
    verdict = _verdict(tmp_path)

    assert fx.names(verdict.get("refused")) == {PLAIN}, verdict
    assert verdict["gate_passed"] is False


def test_the_guides_example_passes_once_the_module_is_there(tmp_path):
    # covers: DK-900b-2-xi
    # angle: criterion
    work = _project(tmp_path)
    fx.write(work / "shop" / "__init__.py", "")
    fx.write(work / "shop" / "badge.py", """\
        def availability(stock):
            return "in stock" if stock else "sold out"
        """)

    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests"], cwd=work,
                          capture_output=True, text=True, timeout=120, check=False)

    assert done.returncode == 0, done.stdout


def test_the_guide_no_longer_calls_a_failing_import_a_good_red():
    # covers: DK-900b-2-xi
    # angle: criterion
    guide = " ".join(_guide().split())

    assert "Failing imports are real signal" not in guide
    assert "all of these are valid red states" not in guide
    assert "refuses it for a test whose entry declares `must_catch`" in guide
