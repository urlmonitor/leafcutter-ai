---
title: ACS-1700 — store connectedness, framing note
type: reference
status: active
created: '2026-08-13'
last_updated: '2026-12-15'
components:
- ac_store
description: PO framing note for the ACS-1700 store-connectedness tree and the RM-100 cap that affects its Rule B, kept beside the tree.
related_docs:
- docs/acceptance-criteria/ac-store/PROJECT_CONTEXT.md
---
# ACS-1700 store-connectedness: framing note for the BA/IT-PO (2026-08-13, PO)

> **Parent document:** [PROJECT_CONTEXT.md](../PROJECT_CONTEXT.md). This note lives here
> because PROJECT_CONTEXT.md is over the doc-length limit and may not grow. When this tree
> merges, add ACS-1700 to PROJECT_CONTEXT.md's governance map ("ACS-1700 = STRUCTURAL +
> PLANNING connectedness of a LIVE AC") with a link here.

ACS-1700 ("Every requirement is connected — to what it belongs to, and to when it
will be delivered") is a NEW root L0 in ac-store, slug folder
`ACS-1700-store-connectedness/`, five L1 children ACS-1700a..e, origin_agent:
product-owner, readiness: draft, priority: medium. Two blocking rules plus their
shared remedy:

- ACS-1700a — Rule A, no orphan criteria. L1/L2/L3 must have a parent that EXISTS
  and BACK-LINKS them. L0 exempt (roots).
- ACS-1700b — Rule B, approved features are on the plan. An L1 may not reach
  readiness: approved unless a roadmap phase claims it (directly or via its L0).
- ACS-1700c — shared remedy: the failure AUTO-DISPATCHES the Product Owner agent.
- ACS-1700d — shared remedy: BULK remediation run for the existing backlog.
- ACS-1700e — PO-initiated prerequisite: classify the level-less records.

RENUMBERED 2026-12-15 (PO): this tree was authored as ACS-1100 on the old
roadmap-tracks branch, parked, and in the meantime main minted ACS-1100 "honest
coverage answers" (a different requirement — every figure states its
denominator). Every record moved ACS-1100* -> ACS-1700*, suffixes unchanged.
Mentions of ACS-1100 in PROJECT_CONTEXT.md refer to main's honest-coverage tree,
NOT to this one. `ACS-1700` established free 2026-12-15 with no directory listing:
`git grep "id: ACS-1700"` against a freshly fetched `origin/main` (no match), a
recursive grep of this workspace's docs/ and tickets/ for any ACS-17xx (no match),
a grep of the shared main working tree's store (no match) and `git log --all -G`
over every local and remote-tracking ref (no commit ever introduced one). The
highest ACS root on main was ACS-1600. Re-verify at merge time.

PLACEMENT rationale: minted as a NEW root L0 (next free hundred; 100–1600 taken)
rather than as L1s under ACS-400. ACS-400's value statement is *authorship*
protection ("cannot be silently rewritten by the wrong agent") — neither rule here
is about who may write. ACS-300 is the COMPONENT registry, not the AC hierarchy.
ACS-400 had 2 free child slots, so this was a FIT decision, not a cap decision:
prefer a sibling L0 whose value statement actually covers the work over grafting
onto an L0 with room.

LOAD-BEARING constraints — carry these into L2/L3, do NOT let them be softened:
1. WHOLE-STORE scope, not staged-files-only, for both rules.
2. BOTH surfaces: pre-commit hook AND CI gate.
3. FAIL CLOSED. An existing staged-files-only check deliberately fails OPEN when the
   parent file is missing; the replacement must fail CLOSED. This is the specific
   defect the user is buying out of. (The orthogonal fail-open-on-INTERNAL-ERROR
   convention from the ACS-900 note still applies — do not collapse the two.)
4. Rule A connectedness is BIDIRECTIONAL: parent exists AND back-links the child.
5. Rule B is SINGLE-DIRECTION: read the mapping from the phase's own declared
   selection of AC subtree roots. Do NOT add a second per-AC field naming a phase —
   a duplicated mapping drifts. Rule B's upstream is the roadmap side (currently
   RM-100d-3/-4/-5, whose L1 home is unsettled; see the RM-100 note below).
6. Rule B exempts draft and reviewed by design. Authoring must never be blocked;
   the gate bites at the approval moment only.
7. ANTI-DUPLICATION (both a and d): one detection implementation shared by the
   per-commit path and the bulk path. A separate bulk scanner will drift and produce
   "clean in bulk, blocked at commit".
8. ACS-1700c's dispatch does NOT soften the block — it makes the block actionable.
   Precedent to copy: the glossary-coverage hook's auto-dispatch of glossary-triage.

Agent-assignment line for the IT-PO: a/b/d/e are .py work in
scripts/commit_guardian/ + scripts/ac_store/ + a CI gate => python-coder; c is
dispatch wiring (hook config + agent invocation), also python-coder. No prose/skill
surface, so no llm-expert child.

## RM-100 is at its 7-L1 cap (2026-08-13, PO) — affects Rule B's upstream

The roadmap L0 RM-100 ("Give every kind of work a place to move forward in parallel")
has exactly 7 active L1 children (RM-100a..g) and NO child_limit_override. Any new
sibling L1 is a hard block by check_ac_limits.py. Three L2s — RM-100d-3 (a phase
states which requirement trees make up its work), RM-100d-4 (audit of double-claimed
/ unclaimed trees) and RM-100d-5 (generated work inherits its source's phase) — are
parked under RM-100d (differentiation) although they are NOT differentiation
behaviours. A PO re-home attempt on 2026-08-13 was refused on the cap. Options
escalated to the user: (a) a sibling L0 RM-200 "Every phase states the work it
contains" per ac-tree-split Pattern A — recommended, since phase↔work selection is a
distinct goal that also feeds ACS-1700b; or (b) child_limit_override: 8 on RM-100 as
an audited temporary waiver. Do NOT widen RM-100d's differentiation benefit text to
cover -3/-4/-5 as a workaround.
