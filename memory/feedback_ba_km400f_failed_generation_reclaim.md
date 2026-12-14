# BA — KM-400f reclaiming failed generations (2026-10-12): placement + fixture-bias learnings

Captured while authoring KM-400f-1-i…vi and KM-400f-3-i (knowledge-management).

## An L2 parent carries NO child cap — prefer L3s over a `child_limit_override`

`check_ac_limits` keys the cap on the **parent's** level, and `_MAX_CHILDREN`
declares only `L0: 7` and `L1: 5`. The loop skips any parent whose level is not a
key, so **a parent whose level is L2 is never capped**. L3 children under an L2 are
uncapped.

Measured placement for this family, 2026-10-12:

| parent | level | work_status | children | cap |
|---|---|---|---|---|
| KM-400f | L1 | todo | 4 | 5 |
| KM-400f-1 | L2 | todo | 0 → 6 | none |
| KM-400f-2 | L2 | todo | 0 | none |
| KM-400f-3 | L2 | todo | 0 → 1 | none |
| KM-400f-4 | L2 | todo | 0 | none |

Seven new records landed with **zero** cap pressure and the L1's fifth slot still
free. When an L1 is near its cap and the new criteria genuinely refine one existing
L2, L3 children beat a waiver on every axis. Count children with
`derive_parent_id()` over the whole store, never by listing the folder.

Companion check from `feedback_ba_done_parent_blocks_new_child.md` still applies and
passed here: KM-400f-1 is `work_status: todo`, so it is an available host. It carries
an `implemented_by` ticket from the same day — an in-flight L2 is still a valid host;
only a `done` one is not.

## Fixture bias is a decomposition subject, not a test detail

KM-400f-1 shipped a declared retention bound plus a working per-generation evaluator,
fully tested, and **aimed at an empty population**. Its read admits only generations
whose publication completed; its criteria describe one active plus retired ones, all
completed; its tests pass against a hand-built 32-generation fixture of exactly that
shape. Measured on the live store the same day: **12 of 12 generation records recorded
a FAILED publication, zero recorded a completed one, and 123,810 nodes belonged to
them.** So the evaluator correctly reported zero generations and zero reclaimable
while the store was full. Two hosted instances were destroyed in four days by the
accumulation it could not see.

The lesson that generalises: **when an AC's existing fixture makes the correct and the
incorrect implementation indistinguishable, that fixture is the specification defect.**
The strongest L3 is one whose `Given` reproduces the REAL measured shape and whose
`test_rationale` names the biased fixture explicitly. Pair it with the
varying-population clause (`add one record, the stated figure must be one greater`) —
a stated count alone is satisfiable by a literal, and a count that moves only on the
biased subset is satisfiable by the very filter the record exists to remove.

## Independent properties an operator assumes coincide

The live store's **active pointer referenced a generation whose publication had NOT
completed**, because the read-only latch caught publication mid-flight. "Active" and
"successfully published" are therefore independent in practice. Any protection keyed on
the derived property (publication outcome) instead of the authoritative one (the
pointer) reclaims the generation currently being served — and widening the population
is exactly what makes that reachable.

The test form that catches it: **flip the derived property and assert the verdicts do
NOT move.** Name both opposite collapses in `must_catch` (retain everything incomplete /
reclaim everything incomplete), because each produces a self-consistent report that a
single-verdict assertion passes.

## A published limit is not a measured ceiling

Both latches occurred **under** the published caps — 169,568/251,326 and
189,950/304,498 against 200,000/400,000. KM-400f-3's thresholds are percentages of the
published figure: the second latch is inside its 90% refusal threshold, but the **first
is under 90% on both axes** (84.8% nodes, 62.8% relationships; 89.7% of nodes even with
the AC's 9,850-node snapshot added), so the AC as specified would have let that
publication proceed with only a node warning. (Corrected 2026-12-14: the original text
said "silently", but the shipped gate warns when either axis crosses 75%.)

The honest decomposition is **not** a new threshold derived from two observations.
KM-400f-3-i requires the report to name the figure it compared against as a *published
limit*, to state the actual refusal point is undetermined, and to cite the recorded
refusals as the reason. Assert what the report **says about its basis**, not the
verdict — the verdict is identical under the right and the wrong basis at the usages
where it matters, so the basis statement is the only observable difference.

## Specify the measurement when the failure mode is hypothetical

All 123,810 generation-tagged nodes DID have a generation record, so
nodes-without-a-record has never been observed. Reclamation criteria for it would be
invented coverage. KM-400f-1-v instead makes the unaccounted count an **explicitly
reported figure** (zero today) and requires the per-generation counts to **sum to the
store's own total** — that sum is what distinguishes a reconciliation that examined
every node from one that examined none and found nothing wrong. State in `notes` that
the non-zero scenarios are CONSTRUCTED, not observed.

## Closing one filter leaves the next one silent

KM-400f-1-i removes the specific filter. KM-400f-1-vi removes the **class**: any
unreadable, refused or partial read must surface as *could-not-assess*, never as a
clean report. Without it, the next filter reproduces the incident. Its tests drive a
backend double that REFUSES a named request and assert the result is distinguishable
from empty-but-healthy — a test checking only the returned reclaimable set passes on
the exact code that destroyed two instances, because that code returned an empty set.
An unobtainable per-item count is reported **undetermined, never zero**: zero is the
plausible wrong default and it propagates into the headroom verdict as evidence of room.

## Two dispatcher premises that did not match the store

- KM-400f-1 was described as `work_status: done`; on disk (worktree **and** main
  checkout) it is `work_status: todo` with an `implemented_by` ticket. Harmless here —
  `todo` is the state that makes it an available host — but check, because `done` would
  have changed the placement decision.
- KM-400f-2 was described as already carrying a BLOCKING PRECONDITION about pin state in
  `amended_by`. No such entry exists anywhere in `knowledge-management` (grep for
  `BLOCKING PRECONDITION` returned nothing); its only entry was the 2026-10-09
  re-parenting note. The ready-only-view precondition was appended as a **new** second
  entry, so the appended note is the first of its kind on that record.

## What already works and must not be re-specified

The pre-existing cleanup operation CAN reclaim a generation whose publication failed —
it guards on active-ness and elapsed retention, **not** on publication outcome. A dry
run on 2026-10-09 found 29 of 32 generations eligible with every stored key cross-checked
against its generation scope. The capability exists; the new retention policy filters it
out of view. Write criteria about the policy's population, never about the cleanup
operation.
