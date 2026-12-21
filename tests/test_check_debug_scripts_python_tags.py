"""Tests for parse_python_tags in scripts/commit_guardian/check_debug_scripts.py.

The docstring regex used ``#.*\\n`` under re.DOTALL for each leading comment
line. ``.`` then also matched newlines, so a run of comment lines could be split
in exponentially many ways, and a file whose docstring never closed backtracked
for minutes (CodeQL py/redos, alerts 5 and 6 in a consumer repository). The
pathological-input tests run the parser in a child process with a timeout, so a
regression fails the test instead of hanging the suite.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

GUARDIAN_DIR = Path(__file__).resolve().parents[1] / "scripts" / "commit_guardian"
sys.path.insert(0, str(GUARDIAN_DIR))

import check_debug_scripts  # noqa: E402

# Generous for a linear scan of a few thousand lines; the old pattern needs
# far longer than this for the same input (2 ** 4999 ways to split it).
_CHILD_TIMEOUT_SECONDS = 20

_CHILD_CODE = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import check_debug_scripts\n"
    "content = sys.stdin.read()\n"
    "print(check_debug_scripts.parse_python_tags(content))\n"
)


def _parse_in_child(content: str) -> str:
    """Run parse_python_tags on ``content`` in a child process, bounded in time."""
    try:
        result = subprocess.run(
            [sys.executable, "-c", _CHILD_CODE, str(GUARDIAN_DIR)],
            input=content,
            capture_output=True,
            text=True,
            timeout=_CHILD_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(
            f"parse_python_tags did not finish within {_CHILD_TIMEOUT_SECONDS}s "
            "on a pathological input: the docstring regex backtracks catastrophically"
        )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def tag_names():
    """Give the parser a known tag vocabulary, independent of the install's config."""
    with mock.patch.object(check_debug_scripts, "REQUIRED_TAGS", ["PURPOSE", "CATEGORY"]), \
            mock.patch.object(check_debug_scripts, "CONTEXT_TAGS", ["TICKET"]):
        yield


class TestPathologicalInputsFinish:
    def test_many_comment_lines_and_no_docstring(self):
        content = "#\n" * 5000 + "x = 1\n"
        assert _parse_in_child(content) == "{}"

    def test_many_comment_lines_and_a_docstring_that_never_closes(self):
        content = "#\n" * 5000 + '"""PURPOSE: never closed\n'
        assert _parse_in_child(content) == "{}"

    def test_many_comment_lines_and_a_single_quoted_docstring_that_never_closes(self):
        content = "#!/usr/bin/env python\n" + "# c\n" * 5000 + "'''PURPOSE: never closed\n"
        assert _parse_in_child(content) == "{}"


@pytest.mark.usefixtures("tag_names")
class TestModuleDocstringIsRead:
    def test_plain_docstring(self):
        content = '"""\nPURPOSE: inspect rows\nCATEGORY: data\n"""\nx = 1\n'
        assert check_debug_scripts.parse_python_tags(content) == {
            "PURPOSE": "inspect rows",
            "CATEGORY": "data",
        }

    def test_shebang_encoding_and_comments_before_docstring(self):
        content = (
            "#!/usr/bin/env python3\n"
            "# -*- coding: utf-8 -*-\n"
            "# a comment\n"
            '"""\nPURPOSE: inspect rows\nTICKET: BO-1\n"""\n'
        )
        assert check_debug_scripts.parse_python_tags(content) == {
            "PURPOSE": "inspect rows",
            "TICKET": "BO-1",
        }

    def test_comment_lines_separated_by_blank_lines(self):
        content = '#!/usr/bin/env python3\n\n# a comment\n\n\n"""\nCATEGORY: data\n"""\n'
        assert check_debug_scripts.parse_python_tags(content) == {"CATEGORY": "data"}

    def test_single_quoted_docstring(self):
        content = "# a comment\n'''\nPURPOSE: inspect rows\n'''\n"
        assert check_debug_scripts.parse_python_tags(content) == {"PURPOSE": "inspect rows"}

    def test_no_docstring(self):
        assert check_debug_scripts.parse_python_tags("import os\nprint(os.getcwd())\n") == {}

    def test_docstring_after_code_is_not_the_module_docstring(self):
        # The old prefix let ``.`` cross newlines, so after a leading comment it
        # reached past code to any later docstring. Only the module docstring
        # carries the tags.
        content = (
            "# a comment\n"
            "import os\n"
            "def f():\n"
            '    """\n    PURPOSE: a function docstring\n    """\n'
        )
        assert check_debug_scripts.parse_python_tags(content) == {}
