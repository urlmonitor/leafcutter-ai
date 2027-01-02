"""
MODULE: kernel.graphs.build_run.done_mark.rehearsal
GOAL: Run the coverage-gated done mark, with its parent roll-up, and the workspace's
    product-truth generator on a copy of the workspace, and keep what they changed.
BUSINESS CONTEXT: ACD-600c-3. A parent reaches main with its last child. The roll-up saves
    bytes in the git directory above the record store, so the store must lie in a repository
    of the run's own, never in whatever repository holds the run's folder.
ARCHITECTURE: The copies are the planning run's trial copy: each its own repository at HEAD,
    inside the run's folder, given the run's uncommitted store files. The mark runs on the stores
    alone, the generator on the whole workspace. The result is saved in the run's folder before the first write into the workspace, so a continued run writes the same
    bytes and does not ask mark_done again.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

from kernel.graphs.build_run import scripts
from kernel.graphs.build_run.request import StageStop
from kernel.graphs.build_run.state import RunEnv
from kernel.graphs.planning import workspace as stores
from kernel.graphs.planning.checks import trial_copy
from kernel.graphs.workspace_steps.tree import Ledger, read_bytes, write_bytes

logger = logging.getLogger(__name__)

_GENERATOR = f"{stores.TRUTH_ROOT}/scripts/generate_product_truth.py"
_PLAN = "mark_done-plan.json"
_SAID = 300


def _generate(env: RunEnv, node: str, copy: Path) -> str | None:
    """Run the copy's generator where the project has one; return what it said if it failed."""
    if not (copy / _GENERATOR).is_file():
        return None
    done = scripts.call(env, node, str(copy / _GENERATOR), ["--quiet"], cwd=copy)
    return None if done.exit_code == 0 else scripts.said(done)


def _add_run_files(root: Path, ledger: Ledger, copy: Path) -> None:
    """Give the copy, which holds the stores as HEAD has them, the run's own store files."""
    for path in ledger.owned():
        if not path.startswith(tuple(f"{store}/" for store in stores.STORES)):
            continue
        data = read_bytes(root / path)
        if data is None:
            (copy / path).unlink(missing_ok=True)
        else:
            write_bytes(copy / path, data)


def _mark(env: RunEnv, node: str, ac_id: str, root: Path, copy: Path) -> dict:
    """Mark the requirement done in the copy; the tests are those of the workspace.

    Raises:
        StageStop: If the requirement is not marked done.
    """
    done = scripts.call(env, node, scripts.FAST_LANE, [
        "mark_done", "--ac-ids", ac_id, "--ac-root", str(copy / stores.AC_ROOT),
        "--test-root", str(root)], cwd=root)
    answer = scripts.answer_of(node, scripts.FAST_LANE, done)
    if done.exit_code != 0 or ac_id not in (answer.get("marked_done") or []):
        raise StageStop(node, kind="step_answer", code="not_done", step_answer=done.stdout,
                        restartable=False,  # a repeat only fails again and would keep the claim
                        remedy=f"the requirement could not be marked done: {done.stdout.strip()}")
    return answer


def _changed(copy: Path) -> dict[str, bytes]:
    """Return the store files of the copy that differ from what is staged there."""
    return {path: (copy / path).read_bytes()
            for path, code in stores.store_changes(copy).items() if code[1] != " "}


def _stage(copy: Path) -> None:
    """Stage the copy's stores, so that only later changes count."""
    present = [store for store in stores.STORES if (copy / store).is_dir()]
    stores.git(copy, "add", "-A", "--", *present)


def _derive(
    env: RunEnv, node: str, root: Path, ledger: Ledger, marked: dict[str, bytes],
) -> tuple[dict[str, bytes], str | None]:
    """Return the marked files with what the generator derives from them.

    The generator runs first on the stores as HEAD has them, and that result is staged in the
    copy: what the store was already behind on is then no change of this run and is not
    committed. The run's own files, its claim among them, come after that, so a status that
    reads the same while claimed and done is still a change.

    Returns:
        The files to write, and what the generator said if it already failed before the mark.

    Raises:
        StageStop: If the generator fails only with the mark.
    """
    with trial_copy.trial_copy(root, env.run_dir / trial_copy.FOLDER) as copy:
        broken = _generate(env, node, copy)
        if broken is not None:
            return marked, broken
        _stage(copy)
        _add_run_files(root, ledger, copy)
        for path, content in marked.items():
            write_bytes(copy / path, content)
        failed = _generate(env, node, copy)
        if failed is not None:
            raise StageStop(node, kind="check_failed", code="product_truth_generate_failed",
                            remedy=f"the product-truth generator failed: {failed}")
        return {path: data for path, data in _changed(copy).items()
                if data != read_bytes(root / path)}, None


def _rehearse(env: RunEnv, node: str, ac_id: str, root: Path, ledger: Ledger) -> dict:
    """Return mark_done's answer and every store file the mark and the generator changed.

    The mark runs on the stores alone: a run folder may lie inside the workspace, and copied
    test files there would be found beside the workspace's own.

    Raises:
        StageStop: If the mark is refused, or the generator fails only after the mark.
    """
    folder = env.run_dir / trial_copy.FOLDER
    with trial_copy.trial_copy(root, folder, others=False) as copy:
        _add_run_files(root, ledger, copy)
        _stage(copy)
        answer = _mark(env, node, ac_id, root, copy)
        files = _changed(copy)
        generated = (copy / _GENERATOR).is_file()
    if generated:
        files, broken = _derive(env, node, root, ledger, files)
        if broken is not None:
            logger.warning("run %s: the product-truth generator already failed before the done "
                           "mark, so no derived file is updated: %s", env.run_id, broken)
            answer = {**answer, "product_truth_error": broken}
    return {"answer": answer, "files": {
        path: base64.b64encode(data).decode("ascii") for path, data in files.items()}}


def planned(
    env: RunEnv, node: str, ac_id: str, root: Path, ledger: Ledger,
) -> tuple[dict, dict[str, bytes]]:
    """Return mark_done's answer and the files to write, worked out once per run."""
    saved = env.work(_PLAN)
    data = read_bytes(saved)
    if data is None:
        data = json.dumps(_rehearse(env, node, ac_id, root, ledger)).encode("utf-8")
        write_bytes(saved, data)
    plan = json.loads(data)
    return plan["answer"], {path: base64.b64decode(text) for path, text in plan["files"].items()}


def shortfalls(output: dict) -> str:
    """Say in plain words what the done mark could not do, from the step's output; empty when
    it did everything.
    """
    said = []
    roll_up = (output.get("parents") or {}).get("error")
    if roll_up:
        said.append("Finished parents may not have been closed; check them by hand. The "
                    f"roll-up said: {str(roll_up)[:_SAID]}")
    broken = output.get("product_truth_error")
    if broken:
        said.append("The product-truth files were not updated, because the project's "
                    "generator already failed before this change. It said: "
                    f"{str(broken)[-_SAID:]}")
    return " ".join(said)


def planned_paths(env: RunEnv) -> set[str]:
    """Return the paths the done mark writes; empty before it was worked out."""
    data = read_bytes(env.work(_PLAN))
    return set() if data is None else set(json.loads(data)["files"])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: The done mark ran on a store outside git, so no parent ever
#   closed and no derived status followed. (#ACD-600c-3)
# - 2026-12-28 [python-coder]: The generator's baseline held the claim, so a status equal for
#   in_progress and done was never committed; what failed is now told. (#ACD-600c-3)
# ====================================================================
