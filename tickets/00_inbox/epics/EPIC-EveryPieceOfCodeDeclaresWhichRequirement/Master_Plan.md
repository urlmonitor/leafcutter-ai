---
title: 'EPIC: Every piece of code declares which requirement and which component it
  serves'
type: epic
epic_name: EPIC-EveryPieceOfCodeDeclaresWhichRequirement
created: 2026-11-17
status: in_progress
components:
- commit_guardian
source_ac: GE-117
depends_on: []
change_target:
- code
- docs
risk_surface:
- contract_boundary
requires_diagram: false
requires_adr: false
---
# EPIC-EveryPieceOfCodeDeclaresWhichRequirement

## Goal

This epic implements AC GE-117: Every piece of code declares which requirement and which component it serves. It consists of 23 ticket(s) generated from the leaf ACs beneath GE-117, assembled in topological build order with all inter-ticket dependencies derived from the AC depends_on graph.

## Tickets

| # | File | Title | Source AC | Depends On |
|---|------|-------|-----------|------------|
| 01 | [01_TICKET-20261117-GE-117a-1.md](./01_TICKET-20261117-GE-117a-1.md) | A changed module docstring naming a registered component satisfies the module-component declaration | GE-117a-1 | — |
| 02 | [02_TICKET-20261117-GE-117a-1-i.md](./02_TICKET-20261117-GE-117a-1-i.md) | A module docstring naming an unregistered component fails as an invalid declaration | GE-117a-1-i | 01_TICKET-20261117-GE-117a-1.md |
| 03 | [03_TICKET-20261117-GE-117a-1-ii.md](./03_TICKET-20261117-GE-117a-1-ii.md) | A changed file with no module docstring is not double-reported by the component-declaration check | GE-117a-1-ii | 01_TICKET-20261117-GE-117a-1.md |
| 04 | [04_TICKET-20261117-GE-117a-2.md](./04_TICKET-20261117-GE-117a-2.md) | How-to guide: naming your file's component in the module docstring | GE-117a-2 | 01_TICKET-20261117-GE-117a-1.md |
| 05 | [05_TICKET-20261117-GE-117b-1.md](./05_TICKET-20261117-GE-117b-1.md) | A changed public symbol docstring referencing a real AC satisfies the symbol-AC declaration | GE-117b-1 | — |
| 06 | [06_TICKET-20261117-GE-117b-1-i.md](./06_TICKET-20261117-GE-117b-1-i.md) | A private symbol is never required to declare an AC, and __all__ overrides the underscore rule | GE-117b-1-i | 05_TICKET-20261117-GE-117b-1.md |
| 07 | [07_TICKET-20261117-GE-117b-1-ii.md](./07_TICKET-20261117-GE-117b-1-ii.md) | A symbol may declare multiple ACs, and every declared reference must resolve | GE-117b-1-ii | 05_TICKET-20261117-GE-117b-1.md |
| 08 | [08_TICKET-20261117-GE-117b-2.md](./08_TICKET-20261117-GE-117b-2.md) | A well-formatted AC reference that points to no existing AC fails as invalid | GE-117b-2 | 05_TICKET-20261117-GE-117b-1.md |
| 09 | [09_TICKET-20261117-GE-117b-3.md](./09_TICKET-20261117-GE-117b-3.md) | How-to guide: citing the AC a public function or class satisfies | GE-117b-3 | 05_TICKET-20261117-GE-117b-1.md |
| 10 | [10_TICKET-20261117-GE-117c-1.md](./10_TICKET-20261117-GE-117c-1.md) | A new decision-history entry carrying a resolvable AC reference satisfies the entry-AC declaration | GE-117c-1 | — |
| 11 | [11_TICKET-20261117-GE-117c-1-i.md](./11_TICKET-20261117-GE-117c-1-i.md) | A new decision-history entry may inherit its enclosing symbol's AC unless it serves a different one | GE-117c-1-i | 10_TICKET-20261117-GE-117c-1.md |
| 12 | [12_TICKET-20261117-GE-117c-2.md](./12_TICKET-20261117-GE-117c-2.md) | How-to guide: the extended decision-history tail-tag with ticket and AC references | GE-117c-2 | 10_TICKET-20261117-GE-117c-1.md |
| 13 | [13_TICKET-20261117-GE-117d-1.md](./13_TICKET-20261117-GE-117d-1.md) | A commit is blocked by default when any in-scope declaration is missing or invalid | GE-117d-1 | 01_TICKET-20261117-GE-117a-1.md, 05_TICKET-20261117-GE-117b-1.md, 10_TICKET-20261117-GE-117c-1.md |
| 14 | [14_TICKET-20261117-GE-117d-2.md](./14_TICKET-20261117-GE-117d-2.md) | A commit whose in-scope declarations are all satisfied proceeds | GE-117d-2 | 13_TICKET-20261117-GE-117d-1.md |
| 15 | [15_TICKET-20261117-GE-117d-3.md](./15_TICKET-20261117-GE-117d-3.md) | A deliberately configured warn tier reports violations without blocking, and block is the default | GE-117d-3 | 13_TICKET-20261117-GE-117d-1.md |
| 16 | [16_TICKET-20261117-GE-117d-4.md](./16_TICKET-20261117-GE-117d-4.md) | How-to guide: understanding and clearing a declaration-guardrail block | GE-117d-4 | 13_TICKET-20261117-GE-117d-1.md |
| 17 | [17_TICKET-20261117-GE-117d-5.md](./17_TICKET-20261117-GE-117d-5.md) | Sequence diagram: the commit-time declaration-enforcement interaction | GE-117d-5 | 13_TICKET-20261117-GE-117d-1.md |
| 18 | [18_TICKET-20261117-GE-117e-1.md](./18_TICKET-20261117-GE-117e-1.md) | Guided autofix inserts the correct declaration so the corrected commit proceeds | GE-117e-1 | 13_TICKET-20261117-GE-117d-1.md |
| 19 | [19_TICKET-20261117-GE-117e-1-i.md](./19_TICKET-20261117-GE-117e-1-i.md) | When the component or AC cannot be inferred unambiguously, autofix prompts instead of guessing | GE-117e-1-i | 18_TICKET-20261117-GE-117e-1.md |
| 20 | [20_TICKET-20261117-GE-117e-2.md](./20_TICKET-20261117-GE-117e-2.md) | A deliberate per-item opt-out with a reason clears the block and stays visible in the diff | GE-117e-2 | 13_TICKET-20261117-GE-117d-1.md |
| 21 | [21_TICKET-20261117-GE-117e-2-i.md](./21_TICKET-20261117-GE-117e-2-i.md) | An opt-out with no reason, or a global silent disable, does not clear the block | GE-117e-2-i | 20_TICKET-20261117-GE-117e-2.md |
| 22 | [22_TICKET-20261117-GE-117e-3.md](./22_TICKET-20261117-GE-117e-3.md) | How-to guide: fixing a missing declaration or deliberately opting out | GE-117e-3 | 18_TICKET-20261117-GE-117e-1.md, 20_TICKET-20261117-GE-117e-2.md |
| 23 | [23_TICKET-20261117-GE-117e-4.md](./23_TICKET-20261117-GE-117e-4.md) | Sequence diagram: the fix-or-opt-out route out of a declaration block | GE-117e-4 | 18_TICKET-20261117-GE-117e-1.md, 20_TICKET-20261117-GE-117e-2.md |

## Dependencies

```
GE-117a-1 (no dependencies)
GE-117a-1-i -> GE-117a-1
GE-117a-1-ii -> GE-117a-1
GE-117a-2 -> GE-117a-1
GE-117b-1 (no dependencies)
GE-117b-1-i -> GE-117b-1
GE-117b-1-ii -> GE-117b-1
GE-117b-2 -> GE-117b-1
GE-117b-3 -> GE-117b-1
GE-117c-1 (no dependencies)
GE-117c-1-i -> GE-117c-1
GE-117c-2 -> GE-117c-1
GE-117d-1 -> GE-117a-1, GE-117b-1, GE-117c-1
GE-117d-2 -> GE-117d-1
GE-117d-3 -> GE-117d-1
GE-117d-4 -> GE-117d-1
GE-117d-5 -> GE-117d-1
GE-117e-1 -> GE-117d-1
GE-117e-1-i -> GE-117e-1
GE-117e-2 -> GE-117d-1
GE-117e-2-i -> GE-117e-2
GE-117e-3 -> GE-117e-1, GE-117e-2
GE-117e-4 -> GE-117e-1, GE-117e-2
```

## Agent Assignments

| Agent | Tickets |
|-------|---------|
| architecture-diagram-author | 17, 23 |
| commit | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 |
| documentation-expert | 04, 09, 12, 16, 22 |
| pr-reviewer | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 |
| pull-request | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 |
| python-coder | 01, 02, 03, 05, 06, 07, 08, 10, 11, 13, 14, 15, 18, 19, 20, 21 |
| test-runner | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 |
| test-writer | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23 |

