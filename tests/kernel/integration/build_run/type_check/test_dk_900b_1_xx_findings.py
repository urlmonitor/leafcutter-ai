"""DK-900b-1-xx: a type error of a drafted file goes back to its author."""

# criterion: DK-900b-1-xx
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.type_check import _typed as ty

pytestmark = pytest.mark.shared_layout_reader

OLD = 'OLD: int = "three"\n\n\n'


def test_a_type_error_in_the_code_goes_to_the_coder_word_for_word(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: reachability
    project = ty.made(install, tmp_path)

    outcome = ty.run(project, codes=[ty.TYPED_CODE, ty.CODE])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == ["test-writer", "python-coder", *ty.FOUR[1:]]
    assert ty.sent(ty.CODE_FINDING) in ty.told(project, "python-coder")[1]
    first, second = ty.greens(project)
    assert first["green"] is True, "only the type check refused"
    assert "types" not in second and "types_not_checked" not in second
    assert "Types were not checked" not in ty.pull_request(project)


def test_an_added_ignore_is_refused_too(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: discrimination
    project = ty.made(install, tmp_path)
    ignored = ty.TYPED_CODE.replace('"three"\n', '"three"  # type: ' + "ignore\n")

    outcome = ty.run(project, codes=[ignored, ty.CODE])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project).count("python-coder") == 2
    assert f"{ty.SOURCE}:{ty.CODE_FINDING.split(':')[1]}: type-ignore comments rose from 0 to 1" \
        in ty.told(project, "python-coder")[1]


def test_an_error_that_was_there_before_is_not_charged(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: discrimination
    project = ty.made(install, tmp_path, {ty.SOURCE: OLD + _answers.BEFORE})

    outcome = ty.run(project, codes=[f"# {_answers.AC_ID}\n{OLD}{_answers.AFTER}"])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == ty.FOUR


def test_a_type_error_in_a_test_goes_to_the_test_writer_and_the_code_is_kept(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: criterion
    project = ty.made(install, tmp_path)

    outcome = ty.run(project, tests=[ty.TYPED_TEST, ty.GOOD])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == [*ty.FOUR[:2], "test-writer", *ty.FOUR[2:]]
    assert ty.sent(ty.TEST_FINDING) in ty.told(project, "test-writer")[1]
    assert (project.workspace / ty.SOURCE).read_text(encoding="utf-8") == ty.CODE


def test_each_author_is_told_only_the_errors_of_its_own_files(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: discrimination
    project = ty.made(install, tmp_path)

    outcome = ty.run(project, [ty.TYPED_TEST, ty.GOOD], [ty.TYPED_CODE, ty.CODE])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == ["test-writer", "python-coder", "python-coder", "test-writer",
                                 *ty.FOUR[2:]]
    assert len(ty.greens(project)[0]["types"]) == 2, "both stand in the record of the gate"
    coder, writer = ty.told(project, "python-coder")[1], ty.told(project, "test-writer")[1]
    charged, other = ty.sent(ty.CODE_FINDING), ty.sent(ty.TEST_FINDING)
    assert charged in coder and other not in coder
    assert other in writer and charged not in writer


def test_a_test_may_name_code_that_does_not_exist_at_the_red_gate(install, tmp_path):
    # covers: DK-900b-1-xx
    # angle: boundary
    project = ty.made(install, tmp_path)
    early = ty.GOOD.replace("import importlib.util\n", (
        "from __future__ import annotations\n\nimport importlib.util\n")).replace(
        "from pathlib import Path\n", (
            "from pathlib import Path\nfrom typing import TYPE_CHECKING\n\n"
            "if TYPE_CHECKING:\n    from scripts.x import Badge\n\nSEEN: Badge | None = None\n"), 1)
    assert "import Badge" in early and "SEEN: Badge" in early

    outcome = ty.run(project, [early], [f"{ty.CODE}\n\nclass Badge(str):\n    pass\n"])

    assert outcome.status == "waiting_host", project.record().failure
    assert ty.roles(project) == ty.FOUR
