---
title: "Decision Kernel — state of the build, 2026-12-20"
type: reference
status: active
created: 2026-12-20
components: [decision_kernel]
description: "Snapshot of what the Decision Kernel can do today, what is still missing, how it behaved in real runs, its known defects and the suggested next steps."
---

# Decision Kernel — state of the build, 2026-12-20

A snapshot taken against `origin/main` at `faf3050ca`, so the work can be picked up
from another machine or session. Nothing in this file changes behaviour.

## Verdict

The kernel is usable today for **single, bounded questions**: choosing between known
options against criteria, and finding where something is in the repository. It is
**not fully built**. Two of its six requirement groups are unfinished, and the
learning side (colony memory) has not started. The last kernel commit was
2026-11-04 and the last recorded run 2026-11-06; nothing has moved since.

## What it is

- Python package [`kernel/`](../kernel/), run as `python -P -m kernel` or through the
  `/leafcutter` Claude Code skill (a Codex skill also exists).
- LangGraph drives each run; Jev makes the decisions; Langfuse records traces.
- Claude Code is the host: it carries out work the kernel hands out
  (`waiting_host`) and relays the kernel's questions to the person (`waiting_human`).
- Commands: `run`, `resume`, `status`, `cancel`, `gaps`, `decisions`, `entities`,
  `install-skill`.
- Size on main: about 32.5k lines in 224 files under `kernel/`, and 244 test files
  (about 37k lines) under `tests/kernel/`.
- Settings: `JEV_API_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in the
  workspace-root `.env`. No Neo4j settings are configured.

## Build status by requirement group

Counts are the `work_status` fields in
[`docs/acceptance-criteria/decision-kernel/`](../docs/acceptance-criteria/decision-kernel/).

| Group | What it delivers | done | in progress | todo |
|---|---|---|---|---|
| DK-100–104 | V0 base: run, resume, decide, trace | 5 | 0 | 0 |
| DK-200 | Use available context before asking the person | 29 | 0 | 0 |
| DK-300 | Understand references to repo files, components and ACs | 37 | 0 | 0 |
| DK-400 | Split a request that holds several questions | 9 | 5 | 43 |
| DK-500 | Reuse the criteria of earlier decisions | 0 | 0 | 65 |
| DK-600 | Decide once on evidence, record it, reuse it | 54 | 0 | 0 |
| **Total** | | **134** | **5** | **108** |

DK-400 detail: detecting a bundled request and proposing a split (DK-400a, DK-400c)
is merged. The person's approval gate (DK-400d), running the parts in order
(DK-400e) and the per-part outcome view (DK-400f) are not built. The split is
switched off in configuration (`split.enabled: false`) until DK-400e-1 lands. The
ticket files under `tickets/00_inbox/epics/EPIC-ABundledRequestThatRoutingTurnsAwayIs/`
still sit in the inbox although part of that work is merged; their status is stale.

## Behaviour in real runs

From the run store of the runtime checkout (51 runs, 2026-10-01 to 2026-11-06):

| Outcome | Runs |
|---|---|
| completed | 28 |
| partial | 4 |
| blocked | 5 |
| failed | 1 |
| cancelled | 6 |
| left waiting for the person | 4 |
| left waiting for the host | 3 |

- 17 decision records are published in [`docs/decisions/`](../docs/decisions/).
- Recorded capability gaps: **evidence synthesis 49 times** and **option generation
  25 times**. The kernel has no native capability for either and falls back to the
  host every time.
- The most recent run (2026-11-06) is parked on a "what kind of answer would you
  like?" question for a bundled request: the DK-400 gap in practice.

**That run store no longer exists.** The runtime checkout
`worktrees/leafcutter-runtime` was removed by a process outside this session at
about 17:06 on 2026-12-20, together with its gitignored run store, checkpoints and
gap observations. It was recreated on branch `runtime/main` at `origin/main`
(`faf3050ca`) with an empty run store. The figures above were read shortly before
the removal and cannot be re-checked.

## Known defects

Found 2026-11-02; not re-verified since.

- **Bundled requests** get a "what kind of answer" question instead of a split
  (see DK-400 above).
- **Entity index unavailable on Windows:** reading it takes 2.2–3.5 s, but
  `config_entity.py` caps the read at 2 s (`le=2`), so runs never get it. AC ids are
  not indexed (the AC owner fails during the build), and nothing refreshes the index
  after a pull. Commit `c1036aa90` (2026-11-04) stops a slow source from ending a run
  with no evidence; whether it also fixes this is unverified.
- **Ideas are ungrounded:** no retrieval runs before the host generates options
  (TICKET-20261001-KernelIdeasGrounding).
- **Supplied evidence is dropped:** `TaskInput.initial_evidence` does not reach the
  decision unless the ids are also listed in `input_payload.evidence_ids`
  (TICKET-20261002-KernelInitialEvidenceReachesDecision).
- **Open PR #1135** (filter proven retrieval query mismatches before Jev selection)
  has waited since 2026-10-10.

## Roadmap position

- `phase_kernel_1_founding` is still **active**. Open exit criteria: a colony-health
  baseline from the first real runs, and a decision on recording policy, template
  and model versions next to the correlation ids, plus an outcome event keyed to the
  decision id. With the run store gone, the baseline has to come from new runs.
- `phase_kernel_2_knowledge` … `phase_kernel_5_specialists` are planned and not
  started: evidence packages for coding models, full feature workflows, learning
  from outcomes, running without Claude Code as host.
- `phase_colony_1_collect` … `phase_colony_5_evolve` are planned and not started.
  The Neo4j statistics store (ADR-065) does not exist; without it learning stays off.

## Suggested next steps

1. Keep the runtime checkout current (`git pull --ff-only` in
   `worktrees/leafcutter-runtime`) before each session that uses the kernel.
2. Finish DK-400d and DK-400e so bundled requests stop getting stuck.
3. Close the evidence-synthesis gap, the one the kernel hits most.
4. Start collecting the colony-health baseline from fresh runs.
5. Only then start DK-500 (criteria reuse) or the Neo4j store.
