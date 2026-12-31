"""
MODULE: tests.kernel.integration.planning_run.edit._analyst
GOAL: Make the scripted business analyst draft the 25 L2/L3 records of the DK-900d-3 scenario,
    and a visibly revised draft of 24 when its starting context holds the person's feedback.
BUSINESS CONTEXT: DK-900d-3. The offline stand-in drafts two records and reads no context, so it
    cannot show whether a second draft replaces the first.
ARCHITECTURE: No kernel import, so the worker process can load this file by path. ``wrapped``
    goes around the business analyst's entry of ``providers._FAMILIES``; the real author still
    runs and supplies the record shape.
"""

from __future__ import annotations

import copy
from typing import Any

FEEDBACK = "Move the planning-run behaviour into its own L1 DK-900d"
FIRST_MARK = "DRAFTMARK"
REVISED_MARK = "REVISEDMARK"
_BRANCHES = ("i", "ii", "iii", "iv")
_FEATURES = 5


def ids(parent: str, *, revised: bool) -> list[str]:
    """The record ids of one draft; the revised one drops the last branch."""
    found: list[str] = []
    for number in range(1, _FEATURES + 1):
        step = f"{parent}-{number}"
        found += [step, *(f"{step}-{suffix}" for suffix in _BRANCHES)]
    return found[:-1] if revised else found


def _draft(proposals: list[Any], *, revised: bool) -> list[Any]:
    """Build the whole draft from the first record the real author proposed."""
    template = proposals[0].data
    parent = template["depends_on"][0]
    mark = REVISED_MARK if revised else FIRST_MARK
    wanted = ids(parent, revised=revised)
    out = []
    for ac_id in wanted:
        step = ac_id.count("-") == parent.count("-") + 1
        data = copy.deepcopy(template)
        then = f"the shopper sees {mark}_{ac_id}"
        data.update(
            id=ac_id, level="L2" if step else "L3", title=f"{mark}_{ac_id}",
            depends_on=[parent] if step else [ac_id.rsplit("-", 1)[0]],
            covered_by=[other for other in wanted if other.startswith(f"{ac_id}-")],
            criteria=f"Given a sold out plant,\nWhen it is restocked,\nThen {then}.")
        data["test_intent"] = [{**data["test_intent"][0], "clause": f"{then}."}]
        out.append(type(proposals[0])(f"{ac_id}.yaml", data))
    return out


def publish(output_target: Any, proposals: list[Any], result_files: list[str], *_: Any,
            **__: Any) -> None:
    """Stands in for ``output.write_batch``, which demands exactly one record per flow node and
    so cannot publish 25 records from this two-node flow. The route's own checks still run."""
    import yaml

    from kernel.standalone_agent import output

    output.write_tree(output_target, {
        item.filename: yaml.safe_dump(item.data, sort_keys=False) for item in proposals
        if item.filename in result_files})


def wrapped(author: Any, *, noted: Any = None) -> Any:
    """Go around the business analyst's author; ``noted`` is told of each provider call."""
    def call(profile: Any, *inputs: Any) -> Any:
        context = inputs[-1]
        if noted:
            noted(context.goal)
        _, proposals, usage, source = author(profile, *inputs)
        made = _draft(proposals, revised=FEEDBACK in context.goal)
        return {profile.files_key: [item.filename for item in made]}, made, usage, source

    return call
