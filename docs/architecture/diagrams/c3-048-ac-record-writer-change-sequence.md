---
title: "AC-Record Writer — One Field Change from Request to Staging — Sequence Diagram"
description: "L3 sequence diagram of one field change through the AC-record writer (scripts/ac_store/ac_record.py), drawn in the order the code runs: request checks, finding the record by id, a done verdict obtained before the lock for a done change, the lock, the recheck, building the candidate, the authority check, deriving the parent of the record as it will be, the candidate check, the swap, the read-back, the answer, and then the commit step staging the changed record and the named parent together. Every refusal and failure leaves as one answer to the caller. The writer is the only party that writes to disk; the commit step is the only party that stages."
type: architecture
flight_level: L3-Component
diagram_type: sequence
status: draft
parent: docs/architecture/components/phantom-done-prevention.md
created: 2026-12-31
last_updated: 2026-12-31
source_ticket: null
components:
  - ac_store
related_docs:
  - docs/reference/ac-record-writer.md
  - docs/architecture/diagrams/c3-045-ac-record-writer-work-status-states.md
  - docs/architecture/diagrams/c3-044-shared-commit-step-route-commits-sequence.md
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f-1.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f-4.yaml
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f-5.yaml
related_code:
  - scripts/ac_store/ac_record.py
  - scripts/ac_store/_ac_record_answer.py
  - scripts/ac_store/_ac_record_authority.py
  - scripts/ac_store/_ac_record_done.py
  - scripts/ac_store/_ac_record_guard.py
  - scripts/ac_store/_ac_record_text.py
  - scripts/ac_store/ac_parent_id.py
  - templates/scripts/commit_changes.py
  - templates/scripts/commit_step_parents.py
tags:
  - ac-store
  - ac-record-writer
  - staging
  - ACS-1800f-5
---

# AC-Record Writer — One Field Change from Request to Staging

This page answers one question: **what happens, in order, when a caller changes one field
of one AC record, and who writes and who stages?**

The writer is `scripts/ac_store/ac_record.py`: the functions `set_field` and `add_item`, or
the commands `set-field` and `add-item`. It is the only party that writes to disk. It writes
the lock file, outside the store, and it deletes stale temporary copies of the record. It also
writes the temporary copy and makes the swap. It starts no git process. The commit step,
`templates/scripts/commit_changes.py`, is the only party that stages. It stages the changed
record and the named parent together.

```mermaid
sequenceDiagram
    autonumber
    participant C as Caller (agent step, script or person)
    box rgb(232,242,255) Writer - the only party that writes to disk
        participant W as ac_record.py
        participant G as _ac_record_guard
    end
    participant D as _ac_record_done and oracle child
    participant F as AC store files on disk
    box rgb(255,243,224) Commit step - the only party that stages
        participant S as commit_changes.py and commit_step_parents.py
    end
    participant I as Private git index

    C->>W: set_field or add_item (id, field, value or item, evidence, wait limit), or the set-field / add-item command
    W-->>C: answer refused_input_not_accepted - bad wait limit, unaccepted input, malformed command
    W->>W: load the protected-field list, check the field and the value against the store schema
    W-->>C: answer refused_unknown_field, refused_value_not_storable, refused_value_not_allowed, or internal_error
    W->>F: find the record by id - read every yaml file in the store, keep the one whose loaded id matches
    W-->>C: answer refused_unknown_id, refused_duplicate_id or refused_unreadable_record
    W->>F: read the record, build a trial candidate in memory - does it load work_status done?
    opt the trial candidate loads work_status done and the record is not done
        W->>D: prepare the verdict - before the lock
        D->>F: hash the target and every record in its covered_by closure (snapshot, read only)
        D->>D: oracle child runs done_proof.verify_done_eligible
        D-->>W: verdict
        W-->>C: answer refused_done_proof - not eligible, oracle unavailable, or no test tree
    end
    W->>G: take the record lock (wait limit)
    G->>G: create or open the lock file in the per-user cache directory, outside the store, and lock it
    W-->>C: answer refused_busy - lock not obtained within the wait limit, file unchanged
    rect rgb(245,245,245)
        Note over W,F: Locked section. The lock is held until the answer is built.
        G->>F: delete leftover temporary copies of this record
        W->>F: read the record bytes
        opt a verdict is held
            W->>D: recheck - hash the snapshot records again
            W-->>C: answer refused_changed_after_read - a snapshot record changed since the verdict
        end
        W->>W: build the candidate text - replace the field or append the item
        W-->>C: answer refused_unreadable_record, refused_duplicate_key, refused_not_a_list or refused_candidate_check
        W-->>C: answer refused_changed_after_read - the candidate now needs a done verdict and none is held
        W->>W: authority check on the value the record will hold, against the evidence
        W-->>C: answer refused_no_authority
        W->>F: derive the parent of the record as it will be - explicit parent field, else derive_parent_id, then locate its file by id (read only)
        Note over W: parent outcome found, top_level or not_determinable. Never a refusal. The parent is never written, locked or staged.
        W-->>C: answer already_set - nothing written, parent named, stage empty
        W->>W: candidate check - it loads, only the named field differs, it reads back as the intended value
        W-->>C: answer refused_candidate_check - differing_fields named
        W->>G: swap in the candidate
        G->>F: write the candidate to a dot-prefixed temporary copy beside the record, fsync
        G->>F: re-read the record - still the bytes read under the lock?
        G->>F: rename the temporary copy over the record - the swap
        W-->>C: answer refused_changed_after_read or failed_write - copy removed, record unchanged
        W->>F: read the record back, compare it whole with the intended record
        W-->>C: answer not_landed_read_back_mismatch - file left as found, no rollback
        W->>W: build the landed answer - value_before, value_after, verdict, parent, stage list
    end
    G->>G: release the lock - close the lock file
    W-->>C: answer landed - stage lists the record path, then the parent path when the parent was found

    Note over C,S: The writer runs no git. Staging belongs to the commit step alone.
    C->>S: commit_changes.py with the stage paths - the changed record and the named parent
    S->>S: refuse a protected branch, a held index or a bad path (see c3-044)
    S->>F: work out each named record's parent (one hop), keep any not already named
    S->>I: read HEAD into a private index
    S->>I: stage the changed record and the named parent, together (update-index)
    S->>S: run the project's checks and commit (see c3-044)
    S-->>C: one commit answer - committed, refused, nothing_to_commit or hook_failed
```

Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)

See also: [AC-Record Writer — work_status States and the Done Guard](c3-045-ac-record-writer-work-status-states.md)
(the states a done change moves between),
[Shared Commit Step — A Route Commits](c3-044-shared-commit-step-route-commits-sequence.md)
(what the commit step does after staging) and the
[AC-Record Writer reference](../../reference/ac-record-writer.md) (inputs, outcomes, answer
keys).

## How refusals and failures leave

Every dashed arrow to the caller is one answer. Each refusal is raised as a `Refusal` where it
is drawn. The `except Refusal` branch of `ac_record._guarded` catches it and turns it into the
one `ac_record.answer.v1` mapping (`_ac_record_answer.build`). The command entry
(`ac_record.main`) prints that mapping once and returns its exit status
(`_ac_record_answer.emit`). The same `_guarded` covers two cases the drawing does not repeat
at every step:

- An `OSError`, decode or YAML error at any step answers `failed_write` (its
  `except (OSError, UnicodeDecodeError, yaml.YAMLError)` branch).
- Any other exception answers `internal_error` (its last branch, through
  `_ac_record_answer.from_exception`).

So no exception reaches the caller, and every refusal still ends in an answer. An answer
raised inside the locked section leaves through the lock's `finally`, which closes the lock
file first (`_ac_record_guard.py:180-181`).

Only `landed` carries a non-empty `stage` (the landed return of `ac_record._change_locked`,
through `_ac_record_answer.stage_list`). `already_set` names the parent but stages nothing
(the `already_set` return of `_change_locked`). Every refusal and failure carries `stage: []`,
the default in `_ac_record_answer.build`.

## Who writes and who stages

| Party | Writes to disk | Stages |
|---|---|---|
| Writer (`ac_record.py`, `_ac_record_guard.py`) | Yes. It writes the lock file, outside the store (`_ac_record_guard.py:171-172`). It deletes stale temporary copies (`:105-110`). It writes the temporary copy (`:118-119`) and makes the swap (`:126`). | No. It starts no git process. |
| Done gate (`_ac_record_done.py`, oracle child) | No record. It hashes and reads only (`take_snapshot`, `:166-177`). | No |
| Commit step (`commit_changes.py`, `commit_step_parents.py`, `commit_step_operation.py`) | No record | Yes. It stages the named paths and their parents in a private index (`commit_changes.py:332-335`, `stage_named` in `commit_step_operation.py:166-183`). |

## Steps and the code that performs them

Numbers are the diagram's `autonumber` values. References into `ac_record.py` and
`_ac_record_answer.py` name the function, not a line, because their line numbers drift. Line
numbers into the other files were re-checked against them on 2026-12-31.

| # | Step | Function (file:line) |
|---|---|---|
| 1 | Caller's request | `ac_record.set_field` / `ac_record.add_item`; command `ac_record.main` → `_command_answer` |
| 2 | Input refusal | the wait-limit and unaccepted-input checks at the top of `ac_record._guarded`; command parsing in `_command_answer` |
| 3 | Protected list, schema check | `authority.load_protected_fields` (`_ac_record_authority.py:72`), called in `ac_record._guarded`; `ac_record._check_request`, called first in `_edit` |
| 4 | Field and value refusals | `ac_record._check_request`; an unusable list or schema answers `internal_error` (`_ac_record_authority.py:55-58`; `ac_record._schema_properties`, mapped by `_ALIASES` in `_ac_record_answer.py`) |
| 5 | Find the record by id | `ac_record._find_store`, then `ac_record._locate` / `_probe`, both called in `_edit` |
| 6 | Lookup refusals | `ac_record._locate`; no store in `ac_record._edit` |
| 7 | Trial candidate | `ac_record._verdict_before_lock` (its read and `_build`), called in `_edit` |
| 8-11 | Verdict before the lock | `done.prepare` (`_ac_record_done.py:180-191`): `take_snapshot` (`:166-177`), `obtain_verdict` (`:136-146`) → `start_oracle_child` (`:104-112`) → `oracle_child_main` (`:217-242`) |
| 12 | Done refusal | `prepare` (`_ac_record_done.py:184-190`) |
| 13-15 | Lock, lock file, busy refusal | `guard.record_lock` (`_ac_record_guard.py:167-181`; lock file `:148-150`, `:171-172`; busy `:175-177`), entered in `ac_record._edit` |
| 16 | Delete stale copies | `guard.remove_stale_copies` (`_ac_record_guard.py:105-110`), called in `ac_record._edit` |
| 17 | Read under the lock | `guard.read_record_bytes` (`_ac_record_guard.py:68-70`), first call in `ac_record._change_locked` |
| 18-19 | Recheck | `ac_record._gate_under_lock` → `done.recheck` (`_ac_record_done.py:194-200`) |
| 20 | Build the candidate | `ac_record._build`, called in `_change_locked`; `replace_field` / `append_item` (`_ac_record_text.py:209`, `:253-269`) |
| 21 | Build refusals | `ac_record._loaded_mapping` / `_loaded_record`; `_find_pair` duplicate key (`_ac_record_text.py:134-141`); `append_item` (`:262`, `:267`) |
| 22 | No verdict held | `ac_record._require_gate`, called in `_change_locked` |
| 23-24 | Authority check | `authority.authorize` (`_ac_record_authority.py:208-216`), called in `ac_record._change_locked` |
| 25 | Derive the parent of the record as it will be | `_ac_record_answer.parent_object` (with `_parent_part`), called in `ac_record._change_locked` on `expected_record` = the loaded record with the field set to the expected value; locate by id `ac_record._find_parent`; `ac_parent_id.derive_parent_id` |
| 26 | Already set | the `already_set` return of `ac_record._change_locked`, carrying that parent |
| 27-28 | Candidate check | `ac_record._candidate_text`; `check_candidate` (`_ac_record_text.py:272-291`), called in `ac_record._change_locked` |
| 29-32 | Swap | `guard.swap_in` (`_ac_record_guard.py:113-135`), called in `ac_record._change_locked`: temporary copy `:118-122`, pre-swap compare `:123-124`, rename `:126` (`replace_record`, `:87-89`) |
| 33 | Swap refusal or failure | `swap_in` (`_ac_record_guard.py:124`, `:128-130`, copy removed `:131-135`) |
| 34-35 | Read back | `ac_record._read_back`, against the same `expected_record` |
| 36 | Landed answer built | the landed return of `ac_record._change_locked`: `_ac_record_answer.build` with the same parent and `_ac_record_answer.stage_list` |
| 37 | Lock released | `record_lock` `finally` (`_ac_record_guard.py:180-181`), when `_change_locked` returns out of the `with` in `ac_record._edit` |
| 38 | Answer to the caller | `ac_record._guarded` returns the mapping; the command prints it (`ac_record.main` → `_ac_record_answer.emit`) |
| 39 | Caller calls the commit step | `commit_changes.py` positional paths. No caller passes the writer's `stage` list on yet (see the differences below) |
| 40 | Commit step's own refusals | `_checked_run` (`commit_changes.py:507-517`) |
| 41 | Parent of each named record | `parent_candidates` (`commit_step_parents.py:70-97`), called at `commit_changes.py:332` |
| 42 | Private index | `_commit_in_private_index` (`commit_changes.py:325-334`, `read-tree` at `:334`) |
| 43 | Stage the record and the parent | `stage_named` (`commit_step_operation.py:166-183`, `update-index` at `:183`), called at `commit_changes.py:335` |
| 44-45 | Checks, commit, answer | `_run_checks_and_commit` (`commit_changes.py:399`, called at `:342`), `_finish` (`:459`, called at `:347`) |

## Built order wins; differences from ACS-1800f-5

ACS-1800f-5 lists the steps in an order that differs from the code in five places. The
diagram follows the code.

| ACS-1800f-5 says | The code does |
|---|---|
| Authority check, then the verdict, then building the new content (criteria and it_requirements) | The verdict comes first, before the lock (`_verdict_before_lock`, called in `ac_record._edit`). Under the lock the candidate is built (`_build`), and only then is the authority check run (`authority.authorize`), both in `_change_locked`. The check needs the value the record will hold, which only the build yields. |
| Deriving the parent after the read-back and after the lock release (criteria: "reading the record back; deriving the parent"; it_requirements: "read-back, lock release, parent derivation, answer") | The parent is derived under the lock, after the build and the authority check, from the record as it will be (`expected_record` in `ac_record._change_locked`). That is still before the candidate check, the swap and the read-back, not after the read-back as the AC says. `already_set` returns with that parent, and the landed answer reuses the same one. |
| Lock release before the answer is built (it_requirements) | The answer is built under the lock (the landed return of `ac_record._change_locked`). The lock is released when `_change_locked` returns out of the `with` block in `ac_record._edit`, just before the answer goes back. |
| it_requirements lists "lock" before both the authority check and the verdict, then says the verdict comes before the lock | Lookup, then verdict, then lock (all in `ac_record._edit`), then recheck (`_gate_under_lock` in `_change_locked`). The it_requirements sentence itself agrees: the verdict is obtained before the lock and rechecked under it. |
| The request starts with "finding the record by id" | The input, protected-list and schema checks run first (`ac_record._guarded`, then `_check_request` at the top of `_edit`). Field, value and enum refusals therefore come before the lookup, with `store_root` and `record_path` null. |

Two steps the AC does not name are drawn because the code runs them. A trial build happens
before the lock and decides whether a verdict is needed (`ac_record._verdict_before_lock`).
Stale temporary copies are deleted under the lock (`guard.remove_stale_copies`, called in
`ac_record._edit`).

**The commit step does not read the writer's `stage` list.** It stages the paths its caller
names and adds each named record's parent from its own `parent_candidates`. That function
derives the parent from the record's `id:` line through `derive_parent_id`. It does not read
an explicit `parent` field, which the writer's `parent_object` lets win. When a caller passes
the full `stage` list, the named parent is staged because it is named. For a record whose
explicit `parent` differs from the id-derived one, the commit step also stages the id-derived
parent. No caller hands the writer's `stage` list to the commit step yet: the ACS-1800g caller
migration is not built.

## Agreement with ACS-1800f-4

No step shows the writer staging, committing or editing the parent. The writer's only arrows
to disk are the lock file, the stale-copy deletion, the temporary copy and the swap of the one
record (steps 14, 16, 30-32). The parent is only read (step 25). Every arrow to the git index
starts at the commit step (steps 42 and 43).

## Legend

| Element | Meaning |
|---|---|
| Solid arrow | A call, a read or a write, in the order the code makes it |
| Dashed arrow to the caller | One answer. The request ends there, with the outcomes named on the arrow |
| Blue box | The writer, the only party that writes to disk |
| Orange box | The commit step, the only party that stages |
| `opt` frame | Runs only when its condition holds |
| Grey frame | The locked section. The per-record lock is held throughout |
| Note | A rule that applies at that point |

## Cross-Links

- Parent: [Phantom-Done Prevention — Real-Effect / Real-Intent Verification (Container Overview)](../components/phantom-done-prevention.md)
- Sibling: [AC-Record Writer — work_status States and the Done Guard](c3-045-ac-record-writer-work-status-states.md)
- Commit step: [Shared Commit Step — A Route Commits](c3-044-shared-commit-step-route-commits-sequence.md)
- Reference: [AC-Record Writer](../../reference/ac-record-writer.md)
- Requirement: [ACS-1800f](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f.yaml),
  drawn for [ACS-1800f-5](../../acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800f-5.yaml)

<!--
====================================================================
DECISION HISTORY
====================================================================
- 2026-12-31 [architecture-diagram-author, ACS-1800f-5]: Initial creation.
  Numbered c3-048, not the unnumbered c3-ac-record-writer-change-sequence.md
  the AC declares: check-diagram-naming requires c{level}-NNN. The allocator
  (scripts/next_diagram_seq.py 3) returned 46 in this workspace, but after
  git fetch origin, c3-046 and c3-047 are on origin/main; c3-048 was free on
  every remote branch and in every local worktree on 2026-12-31. The AC's
  declared_files path is updated to this path in the same change.
  Drawn under the standing scaffold-free pass, decision dec-b10271ebb40b9eaa,
  because scripts/scaffold/new_arch_doc.py does not exist in this repository;
  the frontmatter takes the shape of the sibling c3-045, which has the same
  parent. Steps and order come from the code, not from the AC text.
- 2026-12-31 [architecture-diagram-author, ACS-1800f-5]: Redrawn for the
  code during the origin/main merge. ac_record._change_locked now derives
  the parent after the build and the authority check, from the record as it
  will be (expected_record), before already_set and the swap; the parent
  arrow moved from after the recheck to after refused_no_authority (steps
  20-26 renumbered; 27 onward unchanged). The commit step now works out
  parents before reading HEAD into its private index and stages through
  commit_step_operation.stage_named (steps 41-43 reordered). References into
  ac_record.py and _ac_record_answer.py name functions instead of lines,
  as c3-045 does since 2026-12-28; line references into the guard, done,
  text, authority and commit-step files were re-checked against them.
====================================================================
-->
