---
title: Build-pipeline AC namespace conventions
description: Accumulated conventions for the build-pipeline AC namespace — naming,
  ID numbering, and scope boundaries for BP-series authoring agents.
created: '2026-07-21'
last_updated: '2026-12-14'
type: tutorial
status: active
components:
  - build_pipeline
---
# build-pipeline — Project Context for Authoring Agents

Accumulated conventions for the `build-pipeline` AC namespace. Read this before
authoring or decomposing ACs in this component.

## Folder vs. component-field naming (IMPORTANT)

- On-disk folder is `docs/acceptance-criteria/build_pipeline/` (UNDERSCORE).
- The canonical component **id** in `index.yaml` is `build-pipeline` (HYPHEN),
  prefix `BP`.
- The `component:` field value is INCONSISTENT across existing records:
  - BP-100 family and BP-800 family use `component: build-pipeline` (hyphen).
  - BP-900 family uses `component: build_pipeline` (underscore).
- Convention going forward: use the canonical hyphenated `build-pipeline` for
  the `component:` field (matches `index.yaml`), but write files into the
  underscore `build_pipeline/` folder. New BP-1000 family follows this.

## ID numbering

- L0s occupy hundreds: 100, 200, 300, 400, 500, 600, 700, 800, 810, 900, 1000,
  1100, 1200.
- Next free L0 hundred after BP-1100 was BP-1200 (assigned to the CI test-gate
  goal). Pick the next free hundred for any new L0.
- Deprecated/superseded IDs are reserved permanently — never reuse a numeric slot.

## Drift-detection scope distinction (avoid duplication)

Two SEPARATE drift concepts live here — do not conflate or duplicate:

- **BP-100k** — drift detection for COMPILED workflow OUTPUTS
  (`.claude/workflows/`) via hash manifests, at PRE-COMMIT time. Guards
  generated files against manual edits.
- **BP-1000 (a–d)** — SOURCE-to-shipped parity: every `scripts/` source script
  with a deployed `templates/scripts/` counterpart must be byte-identical, at
  the EPIC-MERGE GATE, via diff. Guards consumers against silently downgraded
  shipped copies. (Origin: EPIC-CodeQualityHooks retrospective KI-2 — the jscpd
  hook's templates/ copy drifted from its scripts/ canonical copy, lost the
  GE-100c measured%/threshold% logic, shipped broken, caught only post-merge.)

When authoring near either of these, cite the other to keep the boundary clean.

## BP-1000 family (source↔template parity) — for BA v3 decomposition

- BP-1000  (L0) — get exactly the tested behavior; no silent downgrade.
- BP-1000a (L1) — shipped scripts byte-identical to tested source. **This L1
  owns the core "scripts/ ↔ templates/scripts/ diff blocks merge on any drift"
  behavior** — decompose the diff/parity mechanism here.
- BP-1000b (L1) — parity runs as a merge gate (timing/enforcement point).
- BP-1000c (L1) — failure names the file and shows the difference (visibility).
- BP-1000d (L1) — only scripts with a deployed counterpart are checked (scope
  clarity, no false alarms on source-only tooling).

## BP-900 family — STATIC build-time guards vs. EMPIRICAL install proof

Added 2026-08-18 (PO run, BP-900i); landed 2026-12-14. BP-900 now holds two
structurally different kinds of L1. Do NOT decompose one into the other's
territory:

- **BP-900a … BP-900g — STATIC.** The build (or the merge gate) inspects
  templates, registries and manifests and reasons about whether the deployed
  tree WOULD be complete. Nothing is installed.
- **BP-900h and BP-900i — EMPIRICAL.** CI actually performs an install and
  inspects the resulting tree. These two are complementary axes of the same
  harness and should SHARE the consumer-simulation CI job and the consumer
  fixture (`unit_tests/portability/_bp900h4_layout_helpers.py`) rather than each
  standing up their own:
  - **BP-900h** — the CLEAN install: build into an empty project, IN PLACE;
    prove it comes out whole (h-1) and idempotent (h-2) behind a blocking
    required check (h-3). The tree never moves. h-4-i varies the layout
    (package-directory name, worktree) but only for declaring files.
  - **BP-900i** — PATH and LAYOUT independence: build into a FOREIGN project
    (not this repo's self-hosted `leafcutter/` + `leafcutter-ai/` workspace),
    then RELOCATE that project to a different absolute path and prove it still
    works. Owns the guarantee and the harness, NOT any specific fix.

Scope trap that this split exists to prevent: **BP-017** owns the specific fix
("symlink shims record relative targets"). BP-900i must be decomposed so it
would also catch the NEXT location-bound artifact, whatever form it takes — a
child AC that only re-asserts BP-017's symlink behaviour has re-scoped the
feature down to the bug that motivated it. BP-016/BP-017 both shipped and were
found by a consumer precisely because every build test installed into this
repo's own workspace layout, where an absolute path always resolves.

Proof-shape rule for both branches (repo standing rule "Gate / Workflow ACs —
Verify Behaviorally, Not by Grep"): the guarantee must be provable by running a
real build and observing the result. Never by reading build source for the
presence of a function call. Every child AC needs a negative control — a
deliberately broken/location-bound install the check is SHOWN to fail on.

### Authoring lessons from the BP-900i decomposition (BA, 2026-08-18)

- **A doc_link's name is not evidence of coverage.** BP-900i was first pointed at
  `unit_tests/portability/test_build_deployment.py` as its existing coverage;
  the directory is called `portability`, but the file had no relocation step and
  no link-target assertion. Grep a candidate anchor for the verbs of the axis
  (`relocat`, `shutil.move`, `readlink`, ...) before citing it.
- **Idempotency is never portability.** Byte-identity between two builds cannot
  detect a machine-bound path: the path is the same in both runs, so it
  compares equal.
- **A fixture-reuse AC states the fixture's known gap, not just its name.**
  Naming a fixture without saying what it cannot yet do sends the implementer to
  a harness that cannot host the assertion. Put the AC that closes the gap in
  `expects_from`.
- **Force genericity with a second negative control of a different kind.** A
  harness AC (BP-900i) stays distinct from the fix it was motivated by (BP-017)
  only if its criterion needs two controls: one generated file, one link
  (BP-900i-2). A check that goes red only on the link control has been narrowed
  back to the bug.
- **"No absolute path anywhere" is false as an invariant.** Interpreter and
  system-tool references legitimately carry one, so that rule is permanently
  red. Scope it to the build machine's own directories: project root, package
  checkout, build temp dir, builder's home.
- **Multi-step scenarios need an ordering proof.** The control must pass before
  the step and fail after it (BP-900i-3: green while the original path exists,
  red once it is removed; BP-900i-4: green on a same-machine move, red on the
  clone). Without the pair, a step can be in the criterion and provably do
  nothing.

Open structural question raised with the user 2026-08-18, still unresolved on
2026-12-14: BP-900's `child_limit_override` is now 9. Because BP-900h + BP-900i
are empirical and BP-900a..g are static, a horizontal split (a new L0 adopting
the two empirical L1s) is the clean fix. It was NOT done because moving L1s
keeps their `BP-900x` IDs, so `check-ac-limits` would still count them under
BP-900 without an ID rename cascade (see the ac-tree-split skill's Pattern A
caveat).

## CI-quality concepts in this namespace — keep them DISTINCT (boundary map)

Four separate quality-gate concepts now live in BP. Do NOT conflate or
duplicate behavior across them when authoring or decomposing:

- **BP-100k** — drift detection for COMPILED workflow OUTPUTS (pre-commit).
- **BP-1000** — SOURCE↔shipped-template parity (epic-merge gate, byte diff).
- **BP-1100** — PHANTOM-DONE prevention: per-ticket, during a drive, proves a
  behavioral feature actually executes (files_touched + outside-in exercise)
  before a ticket may reach `status: done`.
- **BP-1200** — standing CI TEST GATE: on every pull request, the full test
  suite runs and must pass before merge. Distinct from BP-1100 (which is
  per-ticket runtime proof inside a drive) — BP-1200 is a persistent,
  repository-level PR check anchored in branch protection.

BP-1100 = "did THIS ticket's feature run?" (drive-time, per-change).
BP-1200 = "does the WHOLE suite stay green on EVERY PR?" (standing CI gate).

## BP-1100 family (phantom-done prevention) — internal scope boundary (for BA v3)

Phantom-done (a ticket passes every gate while the feature is absent) is OWNED
by BP-1100 — do NOT create a new L0 for any "files_touched accuracy" / "work
reported as done is genuinely done" request; attach it here as a BP-1100 sibling.
The files_touched-accuracy angles are split across DISTINCT L1s — keep them
distinct when decomposing:

- **BP-1100a** — PRE-DISPATCH scope completeness: a behavioral ticket whose
  declared `files_touched` omits the executable surface (lists only docs) is
  flagged BEFORE any coder runs (refinement lens BP-1100a-1 + supervisor
  read-step BP-1100a-2). "Did the ticket declare the right scope up front?"
- **BP-1100e** — POST-CHANGE reconciliation (added 2026-07-01, PO run KI-2):
  before a ticket reaches `status: done`, the files ACTUALLY changed are
  compared against the declared `files_touched`, and a mismatch is flagged so
  it cannot mask missing work (e.g. coder edited docs when source was needed).
  "Did what actually got changed match what was declared?" BP-1100e is the
  opposite-end bookend to BP-1100a — decompose the declared-vs-actual diff
  comparison + the pre-`done` gate point here; do NOT re-derive BP-1100a's
  pre-dispatch behavior. Guard #1 (BP-1100e-1, DONE) flags source files changed
  but not declared.
- **BP-1100f** — REAL-EFFECT / REAL-INTENT proof, distinct from the two
  files_touched angles above (added 2026-07-21, PO run; origin RCA
  /tmp/phantom-rca-bo2300.md — BO-2300 phantom-built twice). Verification must
  key off the change's real EFFECT (the artifact exists on disk) and its stated
  INTENT, not off dispatch TOPOLOGY (agent labels/counts a test mock controls).
  Three benefit angles for the BA to decompose into L2/L3: (1) a step that
  should make a real change is not accepted on "an agent ran" alone — confirm
  the real artifact/effect; (2) a work item whose stated intent (assigned
  helper / how-checked) contradicts the actual thing being changed is caught
  BEFORE implementation begins (RCA Failure #1: python-coder+pytest aimed at a
  .js surface); (3) a step meant to produce a durable result must carry a real,
  actionable instruction — an empty/content-free step is caught, not silently
  passed (RCA Failure #2: bare-object dispatch, no instruction, no consumer).
  Do NOT re-derive BP-1100e-1 (undeclared-file changes) — reference it.

Cross-cutting benefit invariant for the BP-1100 family (and all portable
guardrails): state the benefit in PORTABLE terms — any project that installs
leafcutter and runs build.py must get the check; it must NOT rely on the
leafcutter repo's own root CLAUDE.md (not deployed to consumers per ADR-001).

## BP-1200 family (CI test gate) — for BA v3 decomposition

- BP-1200  (L0) — every PR gets trustworthy proof it didn't break the suite.
- BP-1200a (L1) — the full suite passes deterministically on a FRESH clone with
  no local build artifacts. **This is the prerequisite L1.** HOW the fresh-clone
  gap is closed (build step + shim_map extension, repointing tests, or tracking
  outputs) is deferred to an ADR — do NOT bake a mechanism into the AC text;
  decompose the OUTCOME (suite green + deterministic on clean checkout) here.
- BP-1200b (L1) — a blocking required check fails any PR whose tests fail
  (enforcement point + fast author signal).
- BP-1200c (L1) — the gate is enforced via branch protection on main and cannot
  be bypassed (unbypassable enforcement).
- Fresh-clone background (why the gate didn't already exist): ~36 tests fail at
  IMPORT on a clean checkout because they depend on gitignored build outputs
  (scripts/commit_guardian/, scripts/doc_compliance/, scripts/feedback/) absent
  after a plain clone; developer checkouts only pass on stale local artifacts.

## BP-1500 family — the honesty/ownership boundary (added 2026-09-08, PO run)

BP-1500's L0 criteria opens "Running the build should never cost you anything
you did not ask to give up", but its notes narrow the goal to "is the build's
ACCOUNT of its own work complete and true". Those are not the same goal, and the
gap matters when placing a record:

- **Honesty defects** (the build's report is wrong, vacuous, or unfalsifiable) —
  BP-1500a, b, c, d, e. Fixed by changing what the build SAYS or what it checks.
- **Ownership defects** (the build damages or claims something the adopter owns)
  — BP-1500g. NOT fixed by an honest report. A build that announced the deletion
  in red and did it anyway would satisfy the honesty reading and leave the
  adopter equally badly off.

When a BP-1500 record's harm survives a perfectly truthful report, it is an
ownership record, not a reporting one. Say so in its notes.

### BP-1500g — handoff owed to the BA and IT PO (do not let this evaporate)

BP-1500g ("Your own work in your own project survives every build", L1, draft,
high) was split out of BP-1500b-4 on 2026-09-08 against KI-BP-009. The split was
deliberate and BP-1500b-4 is NOT superseded — full reasoning in BP-1500g's notes.
Two concrete actions were left for the BA/IT PO because L2 content is outside a
PO run's jurisdiction:

1. BP-1500b-4's test_spec entry
   `test_bp_1500b_4_a_default_no_flag_build_does_not_delete_a_real_adopter_owned_skills_directory`
   belongs to BP-1500g now. BP-1500b-4's own test_rationale instructs that it be
   REDIRECTED, not deleted — it is the only entry testing that AC's fourth Then
   clause as a property of the rebuild rather than of the sweep function.
2. BP-1500b-4's COEXISTENCE it_requirement should end up CITING BP-1500g rather
   than carrying the repair itself.

### Two traps when decomposing BP-1500g

- **Do not prescribe where adopter-owned additions live.** There is no safe
  placement today in either direction, and choosing one may need an ADR. The L1
  states the outcome only, deliberately.
- **Survival alone is not the outcome.** The cheapest way to stop the deletion
  is to stop installing the link, which silently stops the package's own
  capabilities arriving. Any L2 set that tests only "the adopter's file
  survived", without also testing that leafcutter's own helpers are still
  reachable in the same project after the same build, leaves that door open.

### Cap position (checked on disk 2026-09-08)

BP-1500 now has **6 L1s against the hard cap of 7, no child_limit_override** —
one slot left. `BP-1500f` was deliberately SKIPPED, not overlooked: it is named
in both BP-1500b's and BP-1500b-3-i's notes as the reserved id for a possible
future L1 lifting out the general "an unexamined check must not look like a
satisfied one" rule. The letter gap is intentional; taking f would have turned
two written pointers into misdirections. A seventh L1 fills BP-1500; an eighth
needs a waiver.
