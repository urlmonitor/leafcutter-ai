---
title: "AC-Record Writer — One Field Change from Request to Staging — Sequence Diagram"
description: "L3 sequence diagram of one field change through the AC-record writer (scripts/ac_store/ac_record.py), drawn in the order the code runs: request checks, finding the record by id, a done verdict obtained before the lock for a done change, the lock, the recheck, deriving the parent, building the candidate, the authority check, the candidate check, the swap, the read-back, the answer, and then the commit step staging the changed record and the named parent together. Every refusal and failure leaves as one answer to the caller. The writer is the only party that writes to disk; the commit step is the only party that stages."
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
        W->>F: derive the parent - explicit parent field, else derive_parent_id, then locate its file by id (read only)
        Note over W: parent outcome found, top_level or not_determinable. Never a refusal. The parent is never written, locked or staged.
        W->>W: build the candidate text - replace the field or append the item
        W-->>C: answer refused_unreadable_record, refused_duplicate_key, refused_not_a_list or refused_candidate_check
        W-->>C: answer refused_changed_after_read - the candidate now needs a done verdict and none is held
        W->>W: authority check on the value the record will hold, against the evidence
        W-->>C: answer refused_no_authority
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
    S->>I: read HEAD into a private index
    S->>F: work out each named record's parent (one hop), keep any not already named
    S->>I: update-index --add --remove - the changed record and the named parent, together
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
is drawn. `_guarded` catches it (`ac_record.py:360-361`) and turns it into the one
`ac_record.answer.v1` mapping (`_ac_record_answer.build`, `_ac_record_answer.py:127-147`).
The command entry prints that mapping once and returns its exit status (`emit`,
`_ac_record_answer.py:159-169`). The same catch covers two cases the drawing does not repeat
at every step:

- An `OSError`, decode or YAML error at any step answers `failed_write` (`ac_record.py:362-364`).
- Any other exception answers `internal_error` (`ac_record.py:365-366`).

So no exception reaches the caller, and every refusal still ends in an answer. An answer
raised inside the locked section leaves through the lock's `finally`, which closes the lock
file first (`_ac_record_guard.py:180-181`).

Only `landed` carries a non-empty `stage` (`ac_record.py:324-326`). `already_set` names the
parent but stages nothing (`ac_record.py:316-318`). Every refusal and failure carries
`stage: []`, the default in `build`.

## Who writes and who stages

| Party | Writes to disk | Stages |
|---|---|---|
| Writer (`ac_record.py`, `_ac_record_guard.py`) | Yes. It writes the lock file, outside the store (`_ac_record_guard.py:171-172`). It deletes stale temporary copies (`:105-110`). It writes the temporary copy (`:118-119`) and makes the swap (`:126`). | No. It starts no git process. |
| Done gate (`_ac_record_done.py`, oracle child) | No record. It hashes and reads only (`take_snapshot`, `:166-177`). | No |
| Commit step (`commit_changes.py`, `commit_step_parents.py`) | No record | Yes. `update-index --add --remove` of the named paths and their parents in a private index (`commit_changes.py:324-326`). |

## Steps and the code that performs them

Numbers are the diagram's `autonumber` values.

| # | Step | Function (file:line) |
|---|---|---|
| 1 | Caller's request | `set_field` / `add_item` (`ac_record.py:369-385`); command `main` → `_command_answer` (`ac_record.py:443-449`, `:402-429`) |
| 2 | Input refusal | `_guarded` (`ac_record.py:352-355`); command parsing (`:407-427`) |
| 3 | Protected list, schema check | `authority.load_protected_fields` (`_ac_record_authority.py:72`), called at `ac_record.py:358`; `_check_request` (`ac_record.py:181-192`), called at `:330` |
| 4 | Field and value refusals | `_check_request` (`ac_record.py:183-192`); an unusable list or schema answers `internal_error` (`_ac_record_authority.py:55-58`, `ac_record.py:121`, alias at `_ac_record_answer.py:60`) |
| 5 | Find the record by id | `_find_store` (`ac_record.py:107-112`, `:331-333`); `_locate` / `_probe` (`:141-159`, `:125-138`), called at `:335` |
| 6 | Lookup refusals | `_locate` (`ac_record.py:150-158`); no store `:332-333` |
| 7 | Trial candidate | `_verdict_before_lock` (`ac_record.py:275-289`, trial build `:282-285`), called at `:337` |
| 8-11 | Verdict before the lock | `done.prepare` (`_ac_record_done.py:180-191`): `take_snapshot` (`:166-177`), `obtain_verdict` (`:136-146`) → `start_oracle_child` (`:104-112`) → `oracle_child_main` (`:217-242`) |
| 12 | Done refusal | `prepare` (`_ac_record_done.py:184-190`) |
| 13-15 | Lock, lock file, busy refusal | `guard.record_lock` (`_ac_record_guard.py:167-181`; lock file `:148-150`, `:171-172`; busy `:175-177`), entered at `ac_record.py:338` |
| 16 | Delete stale copies | `guard.remove_stale_copies` (`_ac_record_guard.py:105-110`), called at `ac_record.py:339` |
| 17 | Read under the lock | `guard.read_record_bytes` (`_ac_record_guard.py:68-70`), called at `ac_record.py:306` |
| 18-19 | Recheck | `_gate_under_lock` (`ac_record.py:292-294`, called at `:308`) → `done.recheck` (`_ac_record_done.py:194-200`) |
| 20 | Derive the parent | `answers.parent_object` (`_ac_record_answer.py:66-92`), called at `ac_record.py:310`; locate by id `_find_parent` (`ac_record.py:162-167`); `ac_parent_id.derive_parent_id` |
| 21 | Build the candidate | `_build` (`ac_record.py:210-219`), called at `:311`; `replace_field` / `append_item` (`_ac_record_text.py:209`, `:253-269`) |
| 22 | Build refusals | `_loaded_mapping` / `_loaded_record` (`ac_record.py:195-207`); `_find_pair` duplicate key (`_ac_record_text.py:134-141`); `append_item` (`:262`, `:267`) |
| 23 | No verdict held | `_require_gate` (`ac_record.py:297-301`), called at `:312` |
| 24-25 | Authority check | `authority.authorize` (`_ac_record_authority.py:208-216`), called at `ac_record.py:315` |
| 26 | Already set | `_change_locked` (`ac_record.py:316-318`) |
| 27-28 | Candidate check | `_candidate_text` (`ac_record.py:222-230`, `:319`); `check_candidate` (`_ac_record_text.py:272-291`), called at `ac_record.py:320` |
| 29-32 | Swap | `guard.swap_in` (`_ac_record_guard.py:113-135`), called at `ac_record.py:321`: temporary copy `:118-122`, pre-swap compare `:123-124`, rename `:126` (`replace_record`, `:87-89`) |
| 33 | Swap refusal or failure | `swap_in` (`_ac_record_guard.py:124`, `:128-130`, copy removed `:131-135`) |
| 34-35 | Read back | `_read_back` (`ac_record.py:239-259`), called at `:323` |
| 36 | Landed answer built | `answers.build` with `answers.stage_list` (`ac_record.py:324-326`; `_ac_record_answer.py:95-100`) |
| 37 | Lock released | `record_lock` `finally` (`_ac_record_guard.py:180-181`), when `_change_locked` returns out of the `with` at `ac_record.py:338-340` |
| 38 | Answer to the caller | `_guarded` returns the mapping (`ac_record.py:359`); the command prints it (`main`, `:449`) |
| 39 | Caller calls the commit step | `commit_changes.py` positional paths. No caller passes the writer's `stage` list on yet (see the differences below) |
| 40 | Commit step's own refusals | `_checked_run` (`commit_changes.py:495-503`) |
| 41 | Private index | `_commit_in_private_index` (`commit_changes.py:317-324`) |
| 42 | Parent of each named record | `parent_candidates` (`commit_step_parents.py:70-97`), called at `commit_changes.py:325` |
| 43 | Stage the record and the parent | `update-index --add --remove` (`commit_changes.py:326`) |
| 44-45 | Checks, commit, answer | `_run_checks_and_commit` (`commit_changes.py:388`, called at `:332`), `_finish` (`:448`, `:336`) |

## Built order wins; differences from ACS-1800f-5

ACS-1800f-5 lists the steps in an order that differs from the code in five places. The
diagram follows the code.

| ACS-1800f-5 says | The code does |
|---|---|
| Authority check, then the verdict, then building the new content (criteria and it_requirements) | The verdict comes first, before the lock (`ac_record.py:337`). Under the lock the candidate is built (`:311`), and only then is the authority check run (`:315`). The check needs the value the record will hold, which only the build yields. |
| Deriving the parent after the read-back and after the lock release (criteria: "reading the record back; deriving the parent"; it_requirements: "read-back, lock release, parent derivation, answer") | The parent is derived under the lock, right after the recheck and before the build (`ac_record.py:310`). It is read-only and is used by `already_set` too. |
| Lock release before the answer is built (it_requirements) | The answer is built under the lock (`ac_record.py:324-326`). The lock is released when `_change_locked` returns out of the `with` block (`:338-340`), just before the answer goes back. |
| it_requirements lists "lock" before both the authority check and the verdict, then says the verdict comes before the lock | Lookup, then verdict (`ac_record.py:337`), then lock (`:338`), then recheck (`:308`). The it_requirements sentence itself agrees: the verdict is obtained before the lock and rechecked under it. |
| The request starts with "finding the record by id" | The input, protected-list and schema checks run first (`ac_record.py:352-358`, `:330`). Field, value and enum refusals therefore come before the lookup, with `store_root` and `record_path` null. |

Two steps the AC does not name are drawn because the code runs them. A trial build happens
before the lock and decides whether a verdict is needed (`ac_record.py:282-285`). Stale
temporary copies are deleted under the lock (`:339`).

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
record (steps 14, 16, 30-32). The parent is only read (step 20). Every arrow to the git index
starts at the commit step (steps 41 and 43).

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
====================================================================
-->
