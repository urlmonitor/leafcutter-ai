"""
MODULE: kernel.graphs.run_list.relayed
GOAL: Show which answers of a run an agent session passed on, by whom and on what words.
BUSINESS CONTEXT: DK-900f-1-v. The last status change is overwritten by the run's next step; who
    reads the run later must still see how it was answered.
ARCHITECTURE: Built from the ledger entries kernel.graphs.run_facts read. The key
    `relayed_answers` is there only when the run has such an answer.
"""

from __future__ import annotations

from typing import Any

from kernel.graphs import run_facts


def shown(facts: run_facts.RunFacts) -> dict[str, list[dict[str, Any]]]:
    """Return {"relayed_answers": [...]}, oldest first, or {} for a run without one."""
    items = []
    for entry in sorted(facts.relayed, key=lambda e: (e.accepted_at, e.interaction_id)):
        if entry.relay is None:
            continue
        items.append({
            "interaction_id": entry.interaction_id,
            "answer": entry.submission.model_dump(mode="json")["response"],
            "channel": entry.channel, "decided_by": entry.submission.actor.id,
            "passed_on_by": entry.relay.passed_on_by, "words": entry.relay.words,
            "said_at": run_facts.iso(entry.relay.said_at),
            "asked_at": run_facts.iso(facts.packets[entry.interaction_id].created_at),
            "recorded_at": run_facts.iso(entry.accepted_at)})
    return {"relayed_answers": items} if items else {}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: The passed-on answers of a run. (#DK-900f-1-v)
# ====================================================================
