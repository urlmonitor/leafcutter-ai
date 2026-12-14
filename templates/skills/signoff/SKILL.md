---
allowed-tools: Read, Edit
description: Use when a phase agent finishes work on a ticket OR when a supervisor
  needs to validate ticket state. Provides the canonical status enum (not_needed |
  needed | signed_off | failed), the atomic sign-off recipe that updates frontmatter
  and the Sign-offs checklist together, the comment-append recipe with parser-strict
  heading schema, the failed-path protocol for blockers, and the validator rules enforced
  by the parity guard. Pulled in by every phase agent (python-coder, sql-coder, pr-reviewer,
  commit, etc.) and by both supervisors (epic-supervisor, ticket-supervisor).
name: signoff
---

# signoff

This skill is the **single source of truth** for ticket-phase status management. Every phase agent invokes it as its final action when given a `ticket_path`; both `epic-supervisor` and `ticket-supervisor` use it to validate ticket state before transitioning.

If you change anything in this file, the parity guard and every consuming agent will see the change at the next invocation — that's the point. Adding a new status or a new comment tag is an edit to this one file, never an ad-hoc choice in an agent prompt.

---

## §1 Status Enum (canonical)

| Status | Meaning | Set by |
|---|---|---|
| `not_needed` | The agent is explicitly excluded from this ticket. Creator/refiner determined the work doesn't require this agent. | `business-analyst`, `refinement` |
| `needed` | The agent is required for this ticket and has not yet completed. | `business-analyst`, `refinement` |
| `signed_off` | The agent ran, the work passed acceptance, and a `## Sign-offs` entry exists with timestamp. | The agent itself, on success. |
| `failed` | The agent ran but the work did not pass acceptance. A `(status: blocker)` comment must accompany. | The agent itself, on failure. |

### Transition rules

- `not_needed` → terminal. Only the supervisor can re-promote to `needed`, and only after explicit user approval.
- `needed` → `signed_off` (success path) or `failed` (failure path).
- `signed_off` → terminal under normal conditions. May be reset to `needed` only if a downstream agent (e.g. `pr-reviewer`) explicitly hands work back via a `(status: handoff)` or `(status: blocker)` comment that names this agent.
- `failed` → `signed_off` after rework, or `needed` if the supervisor decides to retry from scratch.

A ticket is `done`-eligible iff every entry in frontmatter `agents:` is in `{not_needed, signed_off}`.

---

## §1.5 Pre-flight: Task Section Check (mandatory before atomic sign-off)

### Three-Place Parity Rule (CRITICAL — read before proceeding)

The pre-commit guard `check_ticket_signoff_parity.py` validates **three locations simultaneously**. All three must be updated **in this exact order** before committing:

1. **Set `agents.<agent-name>: signed_off`** in frontmatter YAML.
2. **Check the `- [ ] <agent-name>` box** in the `## Sign-offs` section (add `— YYYY-MM-DD HH:MM` timestamp).
3. **Check ALL `- [ ]` task checkboxes** under `### <agent-name>` in the `## Implementation Tasks` section.

A common miss: updating frontmatter and Sign-offs but leaving implementation task checkboxes unchecked — this produces a parity-guard failure on commit that requires an additional edit cycle. Do all three steps before any commit, never fewer.

**Agents marked `not_needed` must NOT appear in `## Sign-offs` at all.** Remove any `- [ ] <agent-name>` row for a `not_needed` agent — orphan Sign-offs entries are also rejected by the parity guard.

---

Before performing the atomic YAML frontmatter update (§2):

1. Locate your `### <your-agent-name>` section under `## Implementation Tasks`
   (if no such section exists, skip to step 4 — you have no tasks).
2. For each task in your section:
   - If the task is complete, change `- [ ]` to `- [x]`.
   - If the task is incomplete because the work is genuinely BLOCKED (dependency
     not met, external gate, prerequisite missing): DO NOT sign off. Instead,
     emit `(status: blocker)` to the supervisor with an explanation. The
     supervisor's failure-adjudication ladder decides escalation.
   - If the task is incomplete and out of scope (not this agent's responsibility),
     add a Comment entry explaining why before proceeding.
3. If using `(status: handoff)`: tasks in OTHER agents' sections (e.g.
   `### test-writer`) may remain unchecked — those are the next agent's tasks.
   The pre-flight only checks YOUR OWN section.
4. Verify that all Acceptance Criteria have been addressed.
5. Only after steps 1–4 may you proceed to the atomic sign-off.

Violation: if you sign off with `- [ ]` tasks remaining in YOUR section,
the pre-commit parity guard (check_ticket_signoff_parity.py) will block
the commit with an error. Fix all tasks first or emit `(status: blocker)`.

---

## §2 Atomic Sign-off Recipe (success path)

When you (the agent) have completed your phase successfully, perform a single `Edit` per surface that updates BOTH the frontmatter `agents:` line and the `## Sign-offs` checklist line. The two surfaces must move together — partial-write states are rejected by the parity guard.

### Inputs

- `ticket_path`: absolute path passed to you by the supervisor.
- `agent_name`: your own name as it appears in the ticket's `agents:` map.
- `now_local`: current timestamp formatted exactly as `YYYY-MM-DD HH:MM` (24-hour, minute resolution, no seconds, no timezone suffix).

### Steps

1. **Read** the ticket file.

   > **STOP — §1.5 first.** If you have a `### <your-agent-name>` section under
   > `## Implementation Tasks`, complete §1.5 task-section check **before** any
   > edit below. The atomic sign-off in this section is the second half of a
   > two-part operation; doing step 2 below without first flipping your `- [ ]`
   > task checkboxes to `- [x]` triggers the `check_ticket_signoff_parity.py`
   > pre-commit guard and blocks the commit phase for the entire epic. The
   > parity guard catches it, but only after work has been done — and the fix
   > requires editing the ticket file again, which the readme-read-guard and
   > frontmatter-guard hooks may re-block. Avoid the entire chain: do §1.5
   > now, before step 2 here.

2. **Edit the frontmatter line.** Find:
   ```
     <agent_name>: needed
   ```
   Replace with:
   ```
     <agent_name>: signed_off
   ```
   Use enough surrounding context in `old_string` (e.g. the line above and below) to make the match unique within the YAML block.
3. **Edit the `## Sign-offs` line.** Find:
   ```
   - [ ] <agent_name>
   ```
   Replace with:
   ```
   - [x] <agent_name> — <now_local>
   ```
   The em-dash separator is `—` (U+2014), not `-`. **The timestamp suffix is mandatory** — writing `- [x] <agent_name>` without ` — YYYY-MM-DD HH:MM` triggers `check_ticket_signoff_parity.py` at commit time and blocks the close-out. This applies to batched close-out commits too: when a supervisor flips multiple checkboxes in one Edit (e.g. `commit` and `pull-request` together), every flipped line must carry its own timestamp.
4. **Call `submit_feedback.py` and capture the feedback_id** following §2a. Do this BEFORE appending the comment.
5. **Append a `## Comments` entry** following §3. Include the `feedback-id:` line as the first line of the comment body.
6. **Self-verify** (required). Re-Read the ticket file. Confirm all three of the following are true:
   - frontmatter `agents:` row shows `<agent_name>: signed_off`
   - `## Sign-offs` line reads `- [x] <agent_name> — YYYY-MM-DD HH:MM`
   - `## Comments` section contains a heading matching the timestamp you just wrote

   If **any** check fails (row still shows `needed`, timestamp absent, etc.), the
   write was silently lost. Do NOT return `ok`. Instead return:
   ```
   {status: "failed", payload: {blocker_summary: "signoff-write-lost"}}
   ```
   and follow the §4 failed-path recipe so the supervisor can halt and report
   the named phase agent to the user.

7. **Stage the ticket file immediately after the sign-off write.** After the
   self-verify passes, run:
   ```bash
   git add <ticket_path>
   ```
   This ensures the sign-off edits (frontmatter status, Sign-offs checkbox, Comments
   entry) are captured in the next commit. Skipping this step causes the ticket file
   to appear as a working-tree residual in `git status --porcelain <ticket_path>`
   after the commit, triggering the Step 5 parity check in `build-single-ticket` and
   requiring a manual fixup. The `check_commit_ticket_staged.py` PreToolUse hook will
   block any `git commit` call if the ticket file has unstaged modifications — staging
   the file here ensures the agent never hits that block in normal operation.

---

## §2a Submit-Feedback Script Call (mandatory before comment append)

Before appending the `## Comments` entry, every phase agent MUST call
`submit_feedback.py` to emit one structured entry to `feedback.jsonl` and
capture the returned `feedback_id`.

### Steps

1. **Choose `--category`**: select the category that best fits the signoff outcome:
   - `complete` — phase done cleanly with no issues.
   - `knowledge-gap` — you had to look things up or make assumptions mid-task.
   - `quality-concern` — you observed a quality issue in upstream work (reviewer-class only).
   - `tooling-issue` — a hook/script/harness blocked or hindered work.
   - `convention-ambiguity` — a project rule was unclear or contradictory.
   - `blocker` — work cannot proceed (use alongside a `blocker` status comment).
   - `success-pattern` — an approach worked unusually well, worth codifying.

2. **Choose `--tags`** (optional): 1–3 kebab-case tags describing the specific instance.
   Run `list_tags.py --category <your-category> --top 5` to see current common tags.

3. **Shell out using separate Bash calls** (each call must be a single command —
   never chain with `&&`, `||`, `;`, or pipes. The Bash tool result contains stdout
   directly, so variable capture like `FB_ID=$(...)` is unnecessary):

   **Call 1** — run the submit script:
   ```bash
   python3 scripts/feedback/submit_feedback.py --ticket <ticket_path> --phase <agent_name> --category <category> --tags <tags_or_omit_flag> --note "<one-sentence note>" 2>/tmp/feedback_err_<ticket_basename>_<agent_name>.txt
   ```
   Read the feedback ID directly from the Bash tool result (stdout).
   `<ticket_basename>` is the ticket file's name (e.g. `03-add-parser.md`).

   **Call 2** (only if Call 1 stdout was empty) — check the sidecar fallback:
   ```bash
   grep -o 'sidecar:[^ ]*feedback_id_[0-9]*.txt' /tmp/feedback_err_<ticket_basename>_<agent_name>.txt
   ```
   If this returns a path like `sidecar:/tmp/feedback_id_12345.txt`, read that
   file in a further call to retrieve the ID. This search reads only your own error
   file, so it returns nothing when your own file holds no `sidecar:` line. A recovery
   file that is missing or empty gives the `written-uncited` marker (step 4), never
   another agent's id. Never fall back to any recovery file your own error file does
   not name, and never list, glob or sort the temp directory.

   **Call 3** (only if Call 1 stdout was empty) — read back this run's own failure line
   (prints nothing and exits 0 when there is none):
   ```bash
   sed -n '/^submit-failed:/p' /tmp/feedback_err_<ticket_basename>_<agent_name>.txt
   ```

   **Why separate calls**: The shell convention (CLAUDE.md) requires each Bash
   tool call to be a single simple command. Compound commands with `$()`, `if`,
   `&&`, or pipes do not match the permission allow-list and trigger confirmation
   prompts. The Bash tool result already provides stdout, making shell variable
   capture redundant.

4. **Capture `feedback_id`** using the recipe above, by INF-500d-3's capture
   precedence: the id on stdout; else the id inside the recovery file named by your
   own `sidecar:` line; else your own `submit-failed:<reason>:<category>` line copied
   verbatim into `feedback-id: (submit-failed:<reason>:<category>)`; else
   `(submit-failed:written-uncited:<category>)` when a `sidecar:` or
   `[submit_feedback] sink:` line exists but no id was recovered; else
   `(submit-failed:facility-unavailable:<category>)` when none of those lines exist.
   The reasons live only in `scripts/feedback/submit_failure_reasons.json`.
   **Do NOT abort signoff** — a failed feedback submission is not a phase failure;
   the sign-off continues unchanged.

5. **Use the `feedback_id`** as the first line of the comment body in §3.

### Single-Edit-per-surface constraint

Each of steps 2 and 3 is one `Edit` call. They cannot be combined into a single `Edit` because the frontmatter and the `## Sign-offs` section are separated by intermediate content. **Both must succeed.** If step 3 fails after step 2 succeeded, you MUST revert step 2 (a third `Edit` reversing the frontmatter change) before returning, otherwise the parity guard will reject the next commit.

---

## §2b Completion Manifest (mandatory for post-epoch sign-offs)

Every phase agent MUST include a `completion_manifest:` YAML block in its sign-off comment body. The manifest records whether each of the agent's acceptance criteria or key tasks completed successfully.

### Placement

The `completion_manifest:` block is placed in the `## Comments` body in this order:

```
feedback-id: fb_2026-05-14_a3f2c891
completion_manifest:
  <checklist_item>: true
  <checklist_item>:
    result: false
    reason: "..."
    remediation: "..."
<prose summary (1–5 sentences)>
```

The `completion_manifest:` block MUST appear after `feedback-id:` and before the prose summary.

### Format Rules

- **`true` items**: bare boolean — no explanation is needed or expected.
  ```yaml
  completion_manifest:
    tests_green: true
    files_touched_match_plan: true
  ```

- **`false` items**: MUST expand to a nested object with three sub-keys:
  ```yaml
  completion_manifest:
    tests_green:
      result: false
      reason: "One assertion failed: expected 200, got 404."
      remediation: "Respawn python-coder with this test failure as input."
  ```
  The three sub-keys are all required: `result` (always `false`), `reason` (non-empty string explaining what failed), `remediation` (non-empty string with the suggested next step).

### Bare-False Rule (malformed manifest)

A manifest item written as:
```yaml
completion_manifest:
  tests_green: false   # bare false — NOT allowed
```
is **malformed**. When the supervisor reads a manifest with a bare `false` value (not a nested object), it:

1. Marks the manifest malformed.
2. Retries once, re-invoking the same agent with a request to expand the bare `false` into a nested object with `result`, `reason`, and `remediation`.
3. If the retry still produces a bare `false`, the supervisor falls through to the §3.4 failure-adjudication halt.

The retry is capped at **1 per phase per ticket** and counts against the same cap as the §3.1 trivial-mechanical retry.

### Legacy Compatibility

Tickets authored before EPIC-CompletionManifestSignoff do not have `completion_manifest:` blocks in their Comments. The supervisor accepts the absence gracefully — it does NOT block progress or require back-fill. This requirement applies only to sign-offs written after the epoch ticket (this ticket, `01_signoff_skill_manifest_section.md`) is merged.

### §2b Manifest Examples

**All passing — items are bare `true`:**

```yaml
feedback-id: fb_2026-05-29_a1b2c3d4
completion_manifest:
  skill_section_inserted: true
  examples_subsection_added: true
  comment_recipe_updated: true
Inserted §2b into signoff SKILL.md; all three implementation tasks complete.
```

**Mixed result — one item failed:**

```yaml
feedback-id: fb_2026-05-29_e5f6a7b8
completion_manifest:
  schema_migration_applied: true
  tests_green:
    result: false
    reason: "test_candle_horizon.py::test_populate_features failed: assertion 200 != 404 on /api/candles endpoint."
    remediation: "Respawn python-coder with the failing test traceback; the endpoint path changed in commit a3c12ff."
  documentation_updated: true
Ran migration successfully; one test is red due to a stale endpoint path — see manifest.
```

---

## §2b.1 Context Capsule (optional — backward-compatible-absent)

The `context_capsule:` block is an **optional** extension to the sign-off comment.
It is written by coder agents (python-coder, sql-coder, frontend-coder) only when
their own pre-completion checks emit a **warn-tier complexity or file-size signal**.
When no warn-tier signal trips, the block is absent — the sign-off is still valid.

### Placement in the comment body

When present, the `context_capsule:` block is placed immediately after the
`completion_manifest:` block, before the prose summary:

```
feedback-id: fb_2026-06-17_a1b2c3d4
completion_manifest:
  code_implemented: true
  tests_passing: true
context_capsule:
  agent_id: python-coder
  intent: "<one sentence>"
  files_touched_rationale: |
    <one line per file>
  consumers_checked: |
    <blast-radius findings, verbatim — not re-derived>
  red_baseline: |
    <test names or "none">
  design_constraints: |
    <split plan and design decisions>
<prose summary>
```

### Required fields

The capsule contains exactly five fields (plus the `agent_id` key):

| Field | Content |
|---|---|
| `intent` | One sentence: what the change achieves and why |
| `files_touched_rationale` | One line per touched file explaining the modification |
| `consumers_checked` | Copied verbatim from blast-radius / research-agent findings |
| `red_baseline` | Test names from test-writer red_baseline, or `"none"` |
| `design_constraints` | File-split plan, error-handling decisions, and boundary choices |

### Length cap and truncation (AC BO-210b-1-i)

The combined character content of the capsule (all field values) must not exceed
**2000 characters**. When truncation is required:

1. Truncate `files_touched_rationale` first (lowest re-use value).
2. Truncate `design_constraints` second.
3. Truncate `red_baseline` third.
4. Never truncate `intent` or `consumers_checked` — these are preserved in full.
5. Append `# TRUNCATED` as the last line of the last truncated field.

A truncated capsule MUST still be valid YAML with all five field keys present.

### Backward compatibility (mirrors §2b legacy-compatibility rule)

Tickets and sign-off entries that do **not** contain a `context_capsule:` block
are fully valid. Supervisors, retrospective-agent, and precommit-autofix skill
accept the absence gracefully — they emit a warning and proceed, never block.
This mirrors the existing `completion_manifest:` legacy-compatibility behavior
(see §2b above).

---

## §2b.2 Cross-Layer Seam Answer (test-writer only, BP-1100g-5)

`test-writer`'s Rule 3 (cross-layer seam test — see
`templates/agents/test-writer.md`) decides, for every piece of work, whether
a layer-boundary seam exists and, if so, mandates a test proving it. Before
BP-1100g-5 that decision had nowhere machine-checkable to land: Rule 1 (test
drift classification) has an exact label in the work record, but Rule 3
mandated nothing observable at all, so a violation was undetectable by
construction. This section is the record shape that closes that gap.

### Key

The fixed key token is `cross_layer_seam_answer`. It is declared **once,
here**, and used **verbatim** — identical spelling, same place in the
manifest — in `templates/agents/test-writer.md`. Do not introduce a second
spelling anywhere; the mechanical reader built in BP-1100g-5-i keys off this
exact string, and a second spelling is precisely the drift this record
exists to prevent.

### Scope — per work item, never per run

`cross_layer_seam_answer` lives inside the `completion_manifest:` block of a
single sign-off comment, which is already scoped to one ticket (one piece of
work). A run that hands off several tickets produces several sign-off
comments, each with its own `completion_manifest:` — and each one's
`cross_layer_seam_answer` must be freshly derived from THAT ticket's own
work. Carrying one ticket's answer forward into a sibling ticket's manifest
in the same run is exactly the failure this scoping exists to prevent.

### Two conforming shapes

**(a) Covered** — a seam exists and was tested:

```yaml
completion_manifest:
  cross_layer_seam_answer:
    result: covered
    producing_side: "<the real producer — module, function, or agent>"
    consuming_side: "<the real consumer — module, function, or agent>"
```

Both `producing_side` and `consuming_side` are required and must name real
things, not restate the fact of coverage. `result: covered` alone ("seam
covered: yes") is not a conforming answer — a reader cannot act on it
without knowing which two sides were pinned together.

**(b) Not applicable** — no seam exists, with a reason:

```yaml
completion_manifest:
  cross_layer_seam_answer:
    result: not_applicable
    reason: "<non-empty — why no layer boundary applies to this work>"
    remediation: "n/a — not_applicable is a first-class outcome, not a defect."
```

This mirrors the structural shape of the existing `{result: false, reason,
remediation}` items used elsewhere in this manifest (see the Format Rules
above) rather than inventing a third parsing convention — a nested object,
never a bare scalar. It deliberately spells the outcome `not_applicable`,
not the literal `false`: a `not_applicable` answer is not a failure (the
Bare-False Rule's automatic supervisor retry exists to correct broken
checklist items, and treating an honest "no seam here" as broken would be
wrong), and generic tooling that scans for `result: false` to find failed
checklist items must not mistake this key for one. What this shape shares
with the Bare-False Rule's shape is structural, not semantic: both are
nested objects rather than a bare scalar, and it is that structural fact —
not the choice of enum string — that keeps a `not_applicable` answer from
being auto-expanded away by the Bare-False Rule (see "reasonless" below).

A `not_applicable` answer with a genuine reason is not a failure and must
never be treated as one: "no seam applies, because this work is a pure
function with no consumer outside its own module" is a complete, honest,
conforming answer. Do not pressure a fabricated seam claim out of an agent
to avoid writing `not_applicable` — a fabricated "covered" costs a real
test's worth of effort and produces a false record, which is worse than an
honest `not_applicable`.

### Three non-conforming states (the reader reports each by name)

- **absent** — the sign-off's `completion_manifest:` has no
  `cross_layer_seam_answer` key at all.
- **reasonless** — `result: not_applicable` is present but `reason` is
  missing or an empty string. This state MUST remain physically writable:
  because `cross_layer_seam_answer` is always a nested object (never the
  bare scalar `false`), a reasonless `not_applicable` does not trip the
  Bare-False Rule and get auto-expanded away before anyone can see it — it
  lands on disk exactly as written, so the mechanical reader in
  BP-1100g-5-i has a genuine reasonless record to detect and report. It is
  still non-conforming; it must simply not be structurally impossible.
- **answered-more-than-once** — the same work item's sign-off carries more
  than one `cross_layer_seam_answer` entry for the same ticket (e.g. one
  written from a conditional branch and a second left over from an
  unconditional line after the same if/else). Emit from exactly one branch
  of the decision, never both — see the BO-1000b-1-i double-recording trap
  referenced in `templates/agents/test-writer.md`'s Rule 3 hand-off record.

### This is a declaration, not evidence

`cross_layer_seam_answer` is a statement `test-writer` writes about its own
work. It is not evidence that the seam test is any good, it feeds no
done/pass/eligibility decision anywhere in the pipeline, and nothing in this
skill (or elsewhere) inspects the named test to verify the declaration is
true. Its only job is to make Rule 3 compliance auditable after the fact —
by the mechanical reader in BP-1100g-5-i, not by this skill.

---

## §2b.3 Reachability Entry-Point Answer (test-writer only, BP-1100g-2)

`test-writer`'s reachability angle (see the Test Angles taught set in
`templates/agents/test-writer.md`) requires a reachability test to invoke the
real production entry point. For the roughly 80% of work that arrives with no
authored plan, nothing upstream can name that entry point — the request
itself says so, via BO-2900g-4's single unresolved sentinel. Before
BP-1100g-2 that judgement was made silently, once per ticket, with no way for
a later reader to see which entry point (if any) the writer actually
resolved, or whether it even looked. This section is the record shape that
closes that gap — the sibling of `cross_layer_seam_answer` (§2b.2) for the
reachability judgement rather than the seam judgement.

### Key

The fixed key token is `reachability_entry_point_answer`. It is declared
**once, here**, and used **verbatim** — identical spelling, same place in the
manifest — in `templates/agents/test-writer.md`. Do not introduce a second
spelling anywhere; a fixed token is what lets BP-1100g-5-i's mechanical reader
(built for `cross_layer_seam_answer`) be extended to this key without
inventing a second convention.

### Scope — per work item, never per run

Exactly like `cross_layer_seam_answer`, `reachability_entry_point_answer`
lives inside the `completion_manifest:` block of a single sign-off comment,
already scoped to one ticket. A run that hands off several tickets produces
several sign-off comments, each with its own `completion_manifest:` — and
each one's `reachability_entry_point_answer` must be freshly derived from
THAT ticket's own work. Never carry one ticket's resolution forward into a
sibling ticket's manifest in the same run.

### Two conforming shapes

**(a) Resolved** — a real entry point was either already named in the
request, or was resolved by `test-writer` using the decision procedure in
`templates/agents/test-writer.md`:

```yaml
completion_manifest:
  reachability_entry_point_answer:
    result: resolved
    entry_point: "<the real production entry point — CLI command, the hook's own runner invocation, slash command, workflow dispatch, or main() invoked with real argv>"
```

`entry_point` is required and must name a real, checkable invocation surface
— not restate the fact of resolution ("resolved: yes" alone is not a
conforming answer, mirroring `cross_layer_seam_answer`'s own rule against a
bare "seam covered: yes"). When the request already named an entry point,
`entry_point` MUST be that value, copied through **unchanged** — writing a
different value, or the unresolved sentinel, in its place is non-conforming
(see "answered-over-a-named-request" below).

**(b) Not found** — the decision procedure's search genuinely found no entry
point:

```yaml
completion_manifest:
  reachability_entry_point_answer:
    result: not_found
    reason: "<non-empty — what was checked and why nothing qualified>"
    remediation: "<non-empty — the suggested next step>"
```

This uses the same three sub-keys as the §2b Bare-False Rule's nested shape
(`result`, `reason`, `remediation`) — a nested object, never a bare scalar —
but it deliberately spells the outcome `not_found` rather than the literal
`false`, for the same reason `cross_layer_seam_answer` spells its negative
`not_applicable` rather than `false`: a reasoned "no way in, and here is what
I looked for" is a first-class conforming answer, not a failed checklist
item, and the Bare-False Rule's automatic supervisor retry exists to correct
broken checklists, not honest negatives. A writer forced to name an entry
point when none exists will invent one; recording `not_found` with a genuine
`reason` is the record this whole gap needs — never pressure a fabricated
`resolved` value out of an agent to avoid writing `not_found`.

### Non-conforming states (the reader reports each by name)

- **absent** — the sign-off's `completion_manifest:` has no
  `reachability_entry_point_answer` key at all, on a ticket where a
  reachability-angle test was written.
- **reasonless** — `result: not_found` is present but `reason` is missing or
  an empty string. Because this key is always a nested object (never the
  bare scalar `false`), a reasonless `not_found` is not intercepted by the
  Bare-False Rule and lands on disk exactly as written — it must remain
  physically writable so the mechanical reader has a genuine reasonless
  record to detect, even though it is still non-conforming.
- **answered-more-than-once** — the same ticket's sign-off carries more than
  one `reachability_entry_point_answer` entry (e.g. one written from a
  conditional branch and a second left over from an unconditional line after
  the same if/else). Emit from exactly one branch of the resolution
  (already-named copy-through, resolved, or not-found), never more than one —
  the same BO-1000b-1-i double-recording trap named in
  `cross_layer_seam_answer`'s own non-conforming states.
- **answered-over-a-named-request** — the request already named a real entry
  point (a non-sentinel value on the request's entry-point field), but the
  recorded `entry_point` differs from it, or the record uses the unresolved
  sentinel instead. When an entry point is already named, the writer's job is
  to copy it through, not to re-judge or discard it.

### This is a declaration, not evidence

`reachability_entry_point_answer` is a statement `test-writer` writes about
its own resolution. It is not evidence that the named test actually entered
that entry point while it ran, it feeds no done/pass/eligibility decision
anywhere in the pipeline, and nothing in this skill (or elsewhere in this
AC's boundary) inspects the test to verify the declaration is true. Whether a
test genuinely went in through the way in is decided exclusively by watching
the run — that is BO-2900a's execution observer (BO-2900a-2), not this
record.

---

## §2c AC Coverage Sign-Off (runs AFTER work, BEFORE phase sign-off checkbox)

### Overview

When a ticket uses the v2 AC format (contains a `## Agent Contracts` section in its body),
every phase agent MUST perform the AC Coverage Sign-Off steps below as the last act before
calling the atomic sign-off recipe (§2). This step is **skipped silently** on v1 tickets
(those without `## Agent Contracts`).

This recipe is defined once here so that all phase agents inherit the behaviour without
duplication. The canonical location for the AC protocol is this section — do not re-implement
or override it in agent templates.

### §2c.1 v1 / v2 Detection Rule

Before doing anything else, check the ticket body:

```
IF ticket body contains "## Agent Contracts":
    → v2 ticket — proceed with §2c.2
ELSE:
    → v1 ticket — skip §2c entirely; proceed directly to §2 (atomic sign-off)
```

This rule is backward-compatible: tickets authored before EPIC-ContractDrivenACs never
contain `## Agent Contracts` and will silently skip the entire AC sign-off flow.

### §2c.2 Per-AC Checkbox Protocol

For v2 tickets, locate **your own agent's block** inside `## Agent Contracts`:

1. Find the section heading `### <your-agent-name>` inside `## Agent Contracts`.
   If no such heading exists for your agent name, skip §2c.2–§2c.3 (you have no ACs).
2. For each checkbox line matching `- [ ] AC-N:` (where N is any integer):
   a. Flip `- [ ]` → `- [x]`.
   b. Append the inline signature `<!-- signed: <your-agent-name> -->` directly after the
      checkbox text on the same line, separated by a single space.
3. Perform all flips as a single `Edit` call so the update is atomic.

**Format example** — before and after:

```markdown
# Before (v2 ticket, your section):
### python-coder
- [ ] AC-1: The skill must include §2c with the per-AC checkbox protocol.
- [ ] AC-2: The AC Coverage table fill protocol is present.

# After python-coder sign-off:
### python-coder
- [x] AC-1: The skill must include §2c with the per-AC checkbox protocol. <!-- signed: python-coder -->
- [x] AC-2: The AC Coverage table fill protocol is present. <!-- signed: python-coder -->
```

### §2c.3 AC Coverage Table Protocol

Every v2 ticket contains an `## AC Coverage` table in its body with columns:
`AC | Test | Implementation | Validated`.

After checking your AC checkboxes (§2c.2), fill **your column** in the table:

| Your agent role | Column to fill | What to write |
|---|---|---|
| `python-coder`, `sql-coder`, `frontend-coder`, `documentation-expert`, `explanation-author`, `how-to-author`, `reference-author` | **Implementation** | One-sentence description of what was done (e.g. `Added §2c recipe to signoff SKILL.md`) |
| `test-writer`, `test-runner` | **Test** | One-sentence description of what test was written or verified (e.g. `test_ac_checkbox_flipper.py::test_flip_checks all green`) |
| `pr-reviewer`, `architect-review` | **Validated** | `ok — YYYY-MM-DD` or `fail — see blocker comment` |
| `ac-validator` | **Validated** | `covered — YYYY-MM-DD` (all channels satisfied) or `partial — <AC-N list>` or `missing — <AC-N list>` |

**`ac-validator` sign-off protocol (mandatory when running as the AC coverage gate):**

When `ac-validator` runs, it is responsible for filling the **Validated** column for
every row in the `## AC Coverage` table (not just its own ACs). It does this as part
of its Step 4 procedure (see `ac-validator.md`). The format rules are:

- `covered — YYYY-MM-DD` — both implementation and test evidence found.
- `partial — YYYY-MM-DD` — one evidence channel found; human judgment required.
- `missing — YYYY-MM-DD` — neither channel found; blocker verdict.

Additionally, `ac-validator` MUST update the `ac_coverage:` frontmatter key to
reflect its findings:
```yaml
ac_coverage: N/M
```
where `N` is the count of ACs classified as **covered** and `M` is the total AC count.

Do NOT fill columns that belong to other agents. Leave them blank if they have not been
filled by a prior agent.

Perform the table update as a separate `Edit` call from §2c.2 so the two writes are
independently reviewable.

**Format example** — before and after:

```markdown
# Before (blank table):
## AC Coverage
| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | | |
| AC-2 | | | |

# After python-coder fills Implementation column:
## AC Coverage
| AC | Test | Implementation | Validated |
|----|------|----------------|-----------|
| AC-1 | | Added §2c recipe to signoff SKILL.md | |
| AC-2 | | Added AC Coverage table fill protocol | |
```

### §2c.4 Position in the Sign-off Flow

The AC Coverage Sign-Off slots into the §1.5 → §2 → §3 sign-off sequence as follows:

```
§1.5  Task-section check (flip your ## Implementation Tasks checkboxes)
§2c   AC Coverage Sign-Off  ← THIS SECTION (flip AC checkboxes; fill coverage table)
§2    Atomic sign-off recipe (frontmatter + ## Sign-offs)
§2a   submit_feedback.py call
§2b   Completion manifest
§3    Comment-append
```

A phase agent MUST complete §2c before calling the atomic sign-off (§2). Leaving AC
checkboxes unchecked while marking `signed_off` in frontmatter is inconsistent and
will be visible as an audit gap in the ticket history.

---

## §3 Comment-Append Recipe

Every phase agent appends one `## Comments` entry per invocation. The heading is parser-strict; the supervisor reads only the heading to decide its next move.

### Heading schema (exact)

```
### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker|question|handoff) <!-- heading-schema-illustration -->
```

- Three hashes (`###`).
- Exactly one space after the hashes.
- Timestamp in the §2 format.
- Em-dash `—` separator (U+2014), surrounded by single spaces.
- Agent name in lowercase-with-hyphens, matching the `agents:` map key.
- Status tag in parentheses, one of the four values listed below.

### Status tags

| Tag | When to use | Effect on supervisor |
|---|---|---|
| `ok` | Phase completed, no concerns. | Spawns the next `needed` agent in natural order. |
| `handoff` | Phase completed and explicitly hands to a named sibling (the prose body MUST name the receiving agent). When dispatched for a machine-parsed result (see the Machine-Parsed Dispatch Output Contract in your agent template), also set `handoff_target: "<agent-name>"` in the returned JSON — the `ticket-supervisor` agent reads the prose body, but the `build-feature.js` / `build-ticket.js` workflow drivers route on this field, not on prose (see BO-3000a). | Spawns the named agent next, regardless of natural ordering. |
| `blocker` | Phase could not complete; another agent must fix something first. | Triggers failure adjudication: respawn sibling, ask user, or escalate to brainstorm-lead. |
| `question` | Phase needs user clarification. | Halts the ticket; surfaces the question to the user. |

### Body

The comment body is structured in this order:

1. `feedback-id:` line (from §2a) — always first. A copyable example shows a spelling
   from §3a Real-id placeholder spellings here, never a concrete id. An entry that signs
   nothing off uses the value in §3c Note entries (not-a-signoff).
2. `completion_manifest:` YAML block (from §2b) — immediately after `feedback-id:`, before prose.
3. Prose summary — 1–5 sentences after the manifest block.

Full body template:

```
feedback-id: fb_2026-05-14_a3f2c891
completion_manifest:
  <checklist_item>: true
  <checklist_item>:
    result: false
    reason: "..."
    remediation: "..."
<prose summary>
```

- For `ok`: a one-liner summarising what changed and any test status.
- For `handoff`: the named recipient and a one-sentence reason. On the machine-parsed
  path, the recipient named here in prose is for the human/ticket-supervisor reader;
  the JSON result MUST separately carry `handoff_target: "<agent-name>"` for the
  workflow drivers, which do not parse this prose.
- For `blocker`: what was attempted, why it failed, and a specific suggested remediation (which agent to respawn, or what user input is needed).
- For `question`: the precise ambiguity and the options the user should choose between.

**Backward compatibility**: tickets authored before EPIC-FeedbackCollection do not
have `feedback-id:` lines, and tickets authored before EPIC-CompletionManifestSignoff
do not have `completion_manifest:` blocks. The parity guard and retrospective-agent
accept their absence gracefully. These requirements apply only to signoffs after
the respective epoch (when `submit_feedback.py` is present, and when the manifest
epoch ticket is merged, respectively).

### Edit pattern

The `## Comments` section is append-only. To append, use `Edit` with:
- `old_string`: the last existing heading + body in the section, OR the section heading itself if no entries exist.
- `new_string`: the same text PLUS your new entry separated by one blank line.

If no `## Comments` section exists yet (legacy ticket), append both the section heading and your entry by anchoring `old_string` on the file's last line.

---

## §3a Real-id placeholder spellings

A Comments-entry example that an agent template or skill gives an agent to copy never shows
a concrete feedback id for the agent to retype. Its `feedback-id:` line carries one of the
spellings below. When you copy such an example, replace the spelling with the id the
submission step printed (§2a step 3), or, when that step failed, with the failure fallback
exactly as §2a step 4 builds it. This is the one list of spellings; the template lint and the
commit-time proof read it from here. Add a spelling to this list before any example uses it.

- `fb_<date>_<short-hash>`
- `<fb_id>`
- `fb_YYYY-MM-DD_XXXXXXXX`

## §3b Heading-schema-illustration mark

The mark is `<!-- heading-schema-illustration -->`. It annotates exactly one line: the Comments
heading line it ends. That heading only shows the shape of a Comments heading; it is not an
entry to copy, and the template lint exempts it. The mark exempts
that one heading and nothing else in its fenced block or its file. Never put the mark on, or
directly above, an entry an agent is told to copy.

## §3c Note entries (not-a-signoff)

A Comments entry that does not sign off the writing agent's own phase records a note: an audit
entry written before the agent's own sign-off, a warning, or a supervisor entry that marks a
skipped phase signed off on that phase's behalf. Its body opens with this exact line, directly
under the heading:

```
feedback-id: (not-a-signoff)
```

This value is written without calling `submit_feedback.py`: the feedback submission step (§2a)
is not run for a note, and no feedback record is filed for it. It never stands in for an id on
an entry that signs off the writing agent's own phase; that entry carries the id the submission
step printed. It never replaces the failure fallback on a phase sign-off whose submission failed;
that entry carries the fallback exactly as §2a step 4 builds it. The value is comment text only:
it is not a feedback category, writer or submission value. Templates and skills that show a note
example carry the literal line and point here; they do not restate this rule.

---

## §4 Failed Path

Use this path when you cannot pass your phase's acceptance criteria after exhausting your own retries (e.g. `commit` after the precommit-autofix loop fails twice; `pr-reviewer` after finding a high-confidence blocker; coder after tests stay red on rewrite).

### Steps

1. **Update frontmatter.** Find `<agent_name>: needed` and replace with `<agent_name>: failed`.
2. **Update `## Sign-offs`.** Find `- [ ] <agent_name>` and replace with `- [ ] <agent_name> — failed <now_local>` (checkbox stays unchecked; `failed` keyword + timestamp signals the state to humans).
3. **Append a `## Comments` entry** with status `blocker` per §3, including:
   - What you tried (1 sentence).
   - Why it failed (1–2 sentences).
   - Suggested remediation: which agent to respawn, or what user input is needed (1 sentence).
4. **Return a structured payload** to your caller (the supervisor):
   ```
   {
     "status": "failed",
     "ticket_path": "<absolute path>",
     "agent": "<agent_name>",
     "blocker_summary": "<one sentence>",
     "suggested_remediation": "respawn <sibling-name> | ask user | escalate to brainstorm-lead"
   }
   ```

The supervisor reads the latest comment heading and the structured payload to decide what to do next.

---

## §5 Validator Rules

A ticket is **valid** iff all of the following hold. The pre-commit guard `scripts/commit_guardian/check_ticket_signoff_parity.py` (ticket 04) enforces these mechanically.

1. **Enum membership.** Every entry in frontmatter `agents:` has a status in `{not_needed, needed, signed_off, failed}`.
2. **Frontmatter ↔ Sign-offs parity.** Every entry in frontmatter `agents:` whose status is NOT `not_needed` appears in `## Sign-offs` with the matching surface representation:
   - `needed` → `- [ ] <name>` (no timestamp, no `failed` keyword).
   - `signed_off` → `- [x] <name> — YYYY-MM-DD HH:MM`.
   - `failed` → `- [ ] <name> — failed YYYY-MM-DD HH:MM`.
   Agents marked `not_needed` do NOT appear in `## Sign-offs`.
3. **No orphan checklist entries.** Every line in `## Sign-offs` corresponds to an entry in frontmatter `agents:`.
4. **Comment heading validity.** Every `## Comments` heading matches the regex:
   ```
   ^### \d{4}-\d{2}-\d{2} \d{2}:\d{2} — [a-z][a-z0-9-]* \(status: (ok|blocker|question|handoff)\)$
   ```
5. **Done-folder invariant.** Tickets located under any `done/` folder must have NO entries with status `needed` or `failed`.

---

## §6 Examples

### §6.1 Clean sign-off (ok path)

**Before** (excerpt):
```yaml
agents:
  research-agent: signed_off
  python-coder: needed
  test-runner: needed
```
```markdown
## Comments
### 2026-05-08 14:30 — research-agent (status: ok)
feedback-id: fb_<date>_<short-hash>
Provided context bundle on candle_horizon dependencies. No blockers found.
```

**After** (`python-coder` has just finished cleanly):
```yaml
agents:
  research-agent: signed_off
  python-coder: signed_off
  test-runner: needed
```
```markdown
## Comments
### 2026-05-08 14:30 — research-agent (status: ok)
feedback-id: fb_<date>_<short-hash>
Provided context bundle on candle_horizon dependencies. No blockers found.

### 2026-05-08 15:12 — python-coder (status: ok)
feedback-id: fb_2026-05-08_bb445566
Implemented procedure_populate_features per spec §4. Inner-loop tests via test-runner all green.
```

### §6.2 Failed path with blocker

**After** (`pr-reviewer` finds a regression):
```yaml
agents:
  python-coder: signed_off
  pr-reviewer: failed
```
```markdown
## Comments
### 2026-05-08 15:12 — python-coder (status: ok)
feedback-id: fb_<date>_<short-hash>
Implemented procedure_populate_features per spec §4. Tests green.

### 2026-05-08 15:25 — pr-reviewer (status: blocker)
feedback-id: fb_<date>_<short-hash>
procedure_populate_features.sql:142 uses `WHERE last_evaluated > NOW()` but the fix in commit e41ff33 requires `>= NOW() - INTERVAL '1 year'`. This is a regression. Recommend respawning sql-coder with this finding as input.
```

### §6.3 Handoff to named sibling

**After** (`architect-review` defers detail to coder):
```yaml
agents:
  architect-review: signed_off
  python-coder: needed
```
```markdown
## Comments
### 2026-05-08 14:45 — architect-review (status: handoff)
feedback-id: fb_<date>_<short-hash>
Approach approved at the architecture level (extract a writer interface; thin adapter for live vs historic). Handing to python-coder for implementation; no further architectural review needed unless the writer interface needs more than 2 implementations.
```

If this sign-off is on the machine-parsed dispatch path (see your agent template's
Machine-Parsed Dispatch Output Contract), the JSON result for the same phase MUST
also carry `handoff_target: "python-coder"`. The comment prose above is what a human
or the `ticket-supervisor` agent reads; `handoff_target` is the only field the
`build-feature.js` / `build-ticket.js` workflow drivers route on.

---

## §7 Knowledge Capture Step

### §7 Knowledge Capture Step (mandatory, runs before sign-off is declared complete)

After the atomic sign-off write (§2) succeeds, invoke the knowledge-capture prompt:

> "Did you discover anything during this ticket that future-you would have benefited from knowing at the start? (no / yes)"

**No path**: run the ONE command documented in the `agent-telemetry` skill's
`Nothing-to-record capture attempt` section, then proceed — sign-off is complete
(ADR-034 Amendment 2 A2.3). Fill `<agent>` with your own agent name and
`<ticket>` with the ticket you are signing off. Run it exactly as written
there, and do not add a `--log` or `--sink` argument.

This records that you ran the capture step and had nothing to record. It
writes a capture attempt to telemetry, not to the knowledge record, so no
learning is created. `--ticket` is optional: include it only when you have a
ticket path in hand, otherwise leave it out. **Fail open:** if the command
prints a warning or exits non-zero, do not retry or work around it — finish
your sign-off anyway. You do NOT write a `recorded` attempt yourself: the
helper in the Yes path below does that after a successful capture (A2.4).

**Yes path**:
1. Ask: "Describe the learning in one to three sentences."
2. Record one `knowledge_captured` event by running the emit helper as ONE
   command, with the learning from step 1 as `--text`. Run exactly this, filling
   in the angle-bracket values; do not add a `--sink` argument, and do not
   compose or write the event yourself — the helper resolves the sink this
   install declared, writes the one JSONL line, and escapes any newlines in the
   text:

   ```bash
   python3 {{config.output_root}}/scripts/knowledge/emit_knowledge.py --agent <agent> --component <component> --destination <destination> --entry-kind <kind> --text '<learning>' --ticket <ticket>
   ```

   Quoting rule: the learning goes inside single quotes, which stop the shell
   from expanding backticks, `$(...)` and `$VAR`. Any single quote inside the
   learning is written as `'\''` (close quote, escaped quote, reopen). For
   example, the learning `don't panic` is written `'don'\''t panic'`.

   `--ticket` is optional: include it only when you have a ticket path in hand,
   otherwise leave it out. If you cannot classify the learning, pass
   `--entry-kind unclassified --destination "(unrouted)"` (ADR-034 Amendment 1
   A1.3): the helper records that sentinel pair as it is and the harvester
   keeps the record unrouted until it can be classified. **Fail open:** if the
   helper prints a warning or exits non-zero (for example the install has no
   usable sink declaration), do not retry or work around it — finish your
   sign-off anyway. If the command exited non-zero, also record the failure
   as the `agent-telemetry` skill's `Failed capture attempt` section directs
   (ADR-034 Amendment 2 A2.8).

   The JSON below documents the record the helper writes; you do not produce it
   by hand.

   Per ADR-034 (Knowledge Write Ownership), running the helper is the agent's
   entire obligation: the agent does not classify the learning, does not pick
   a destination knowledge surface, and does not write to one — the harvester
   (`scripts/knowledge/harvest_learnings.py`, invoked via the
   `knowledge-harvester` agent) is the sole writer and performs whatever
   routing is needed when it later drains the sink. Do NOT load
   `route-learning` or `capture-learning` to reach this step — ADR-034 §2
   item 3 retired both names, neither has ever existed under
   `templates/skills/` or `.claude/skills/`, and re-introducing either name
   (under any spelling) is the defect this step exists to close. **This
   step is the single normative definition of the `knowledge_captured`
   emission shape for the whole package.** The Knowledge Loop — Emission
   block in each v3 agent template (`templates/agents/product-owner.md`,
   `templates/agents/business-analyst.md`, `templates/agents/it-po.md`)
   references this step by path instead of restating the field list — if a
   template's emission block ever appears to disagree with what is written
   here, this step is correct and the template is stale and must be fixed to
   match, never the reverse.

   ```json
   {
     "event": "knowledge_captured",
     "timestamp": "<ISO-8601>",
     "agent": "<agent-name>",
     "component": "<component-id>",
     "destination": "<routed_file_path>",
     "entry_kind": "<entry_kind>",
     "ticket": "<ticket_path>",
     "text": "<the learning body, exactly as the agent wrote it>"
   }
   ```

   **Required of every producer:** `event`, `timestamp`, `agent`, `component`, `destination`, `entry_kind`, `text`.

   **`text` — REQUIRED OF THE PRODUCER, OPTIONAL TO THE CONSUMER.** An
   emitting agent MUST populate `text` with the non-empty learning body from
   step 1 above, as one JSON string (newlines escaped, no multi-line
   pretty-printing, no raw markup fragments — this is one JSONL line). A
   reader/consumer MUST accept a record without it: this is the whole
   backward-compatibility story for the 28 six-field records already on disk
   (none of them carry `text`) — they stay structurally valid on read, and a
   missing `text` is a **classification** (ineligible-to-write, per
   `INF-700c-1`) rather than a parse error or a validation failure. Do not
   tighten a reader to require `text` — that would invalidate every
   pre-existing record.

   **`entry_kind` and `destination` — no classification procedure is defined
   here.** Both fields used to be `route-learning`'s output; with that skill
   retired and nothing replacing it inline, this step does not ask the agent
   to classify or route. Pass the literal sentinel values `unclassified` and
   `(unrouted)` (the `--entry-kind` and `--destination` arguments above)
   whenever you cannot classify the learning. This is a deliberate non-value, not a
   vocabulary or sink-path decision: `INF-400c-5` owns the real `entry_kind`
   vocabulary and `INF-400c-4` owns the destination/sink path, and this step
   must not pre-empt either. `route-knowledge`
   (`templates/skills/route-knowledge/SKILL.md`) was evaluated as a drop-in
   classifier for this spot and rejected: its 16-value `target_surface`
   taxonomy overlaps the harvester's 11-value `_KNOWN_ENTRY_KINDS` on only 4
   values (ADR-034 §2, "Consequences that follow mechanically"), and its
   output shape (`{target_surface, path, rationale}`) does not match this
   record's `{entry_kind, destination}` fields — per that same ADR, a
   vocabulary reconciliation is a prerequisite of any repoint, not a
   follow-up to one. The harvester already treats an unrecognised
   `entry_kind` as unroutable-but-retryable rather than discarding it
   (`unroutable_by_kind` / `outstanding`, never dropped on this account), so
   emitting `"unclassified"` costs no record — it only defers real routing to
   `INF-400c-5`.

   **Optional — `ticket`:** include it only when the emitting agent has a
   ticket path in hand. Phase agents invoked with a `ticket_path` — this
   skill's own call sites — include it. The v3 AC-authoring agents
   (`product-owner`, `business-analyst`, `it-po`) run outside any ticket and
   omit the field entirely; its absence is not an error and is not a
   deviation from this shape.

   **Consumer guard (load-bearing — read this before writing any code that
   reads this sink):** `ticket` MUST NOT be used by any consumer — script,
   hook, harvester, report, or dedupe/idempotency key — to key, group, count,
   or deduplicate `knowledge_captured` records. It is present-when-available
   metadata only. Conformance to this shape, and any idempotency digest
   computed over it, are both defined over the **required** field set above
   only.

   **The one consumer that violated this guard has been brought into line.**
   `scripts/knowledge/harvest_learnings.py` `_event_hash` used to key its
   digest on `(ticket, timestamp, destination, entry_kind)`, with `ticket`
   empty in every one of the 28 records on disk — one of four key components
   a constant. `INF-400b-2-i` re-keyed it onto `_REQUIRED_DIGEST_FIELDS`
   (`timestamp, agent, component, destination, entry_kind`) and now excludes
   `ticket` and `text` from identity explicitly. So this guard describes the
   codebase as it is, not as it is being brought to be. It stays stated
   because the next consumer is the one at risk: `ticket` looks like an
   identifier and is not one.

   **Scope of "normative": the record's SHAPE, not its destination.** Which
   file these events are written to was a separate question from the
   record's shape, and `INF-400c-4` has since settled it: this install's
   build-time declaration at `config/knowledge_sink.json`, which the emit
   helper in step 2 reads for you, is now the single
   knowledge-emission sink every producer resolves against — the earlier
   mismatch, where producers appended to the telemetry stream while
   `harvest_learnings.py` read a separate emissions file in the install's
   declared log root (a file that never existed), no longer applies. This step still defines only what a record looks
   like; the destination is now defined by that declaration, not by this
   step.

This step is **mandatory** — skipping it outright is a protocol violation.
`route-learning` and `capture-learning` are retired and this step no longer
asks an agent to load either, so their absence is not a condition that can
occur here anymore. The one recognised escape hatch is a failure of the emit
helper itself (it warns or exits non-zero, e.g. the build-time sink
declaration is missing or stale): log a warning and proceed — do not block
sign-off. When the helper exited non-zero, the proceed-anyway branch leaves
a countable failure record: run the ONE command in the `agent-telemetry`
skill's `Failed capture attempt` section, exactly as written there (ADR-034
Amendment 2 A2.8). Include `--ticket` only when you have a ticket path in hand.

---

## §8 Anti-Patterns

- **Don't** sign off without appending a comment. The comment is the audit trail.
- **Don't** use timestamps with seconds (`HH:MM:SS`) or timezone suffixes — minute-resolution local time is the convention, full stop.
- **Don't** mark yourself `signed_off` if any of your work failed. Use `failed` and let the supervisor adjudicate.
- **Don't** invent new status values or comment status tags. Adding new ones is an edit to this skill, never an ad-hoc choice in an agent prompt.
- **Don't** edit other agents' lines in `agents:` or `## Sign-offs`. You only ever modify your own row.
- **Don't** combine your sign-off Edit with substantive content edits in a way that obscures the audit trail. Sign off in its own dedicated Edit pair after your work is complete.
- **Don't** skip the `submit_feedback.py` call (§2a). If the script fails, record the id or the reasoned `(submit-failed:<reason>:<category>)` marker by §2a step 4's precedence and proceed — do not abort signoff. An empty feedback entry is not a valid substitute for calling the script.
