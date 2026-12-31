---
title: "Reference: AC-Record Writer"
description: "Lookup for the AC-record writer (scripts/ac_store/ac_record.py): the request inputs, the closed outcome table with exit statuses, the fifteen answer keys, addressing rules, write guarantees, the wait limit, protected fields and their evidence, done refusals, and the parent and stage answer parts."
type: reference
status: active
created: 2026-12-23
last_updated: 2026-12-31
components:
  - ac_store
related_docs:
  - docs/reference/ac-schema.md
  - docs/architecture/diagrams/c3-045-ac-record-writer-work-status-states.md
  - docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800c-4.yaml
---

# AC-Record Writer

Lets a caller (a script, an agent, a graph node) look up what to send to the AC-record writer, every outcome it can answer with, what each answer field means and what the caller does next.

The writer changes one top-level field, or adds one item to one list field, of one AC YAML record. Every invocation prints exactly one JSON document of schema `ac_record.answer.v1` and returns an exit status that agrees with its `outcome`.

---

## Request Inputs

Six inputs exist. The command parser, the module signatures and the constant `REQUEST_INPUTS` follow one declaration.

| Input | CLI option | Python parameter | Type | Required | Meaning |
|---|---|---|---|---|---|
| `id` | `--id` | `ac_id` (first positional) | string | Yes | Id of the record to change. |
| `field` | `--field` | `field` (second positional) | string | Yes | Top-level field name; must be a property of `config/ac_store_schema.json`. |
| `value` | `--value-json` | `value` | any JSON value | `set-field` only | The value the field holds afterwards. |
| `item` | `--item-json` | `item` | any JSON value | `add-item` only | The one item added to the list field. |
| `evidence` | `--evidence-json` | `evidence=None` | JSON object | No | A signed grant, needed only for a protected field (see Protected Fields). |
| `wait_limit` | `--wait-limit` | `wait_limit_seconds=10.0` | number of seconds | No | How long to wait for the record lock (see Wait Limit). |

| Entry | Command or call | Notes |
|---|---|---|
| Command line | `python3 scripts/ac_store/ac_record.py set-field --id ID --field F --value-json J` | `add-item` takes `--item-json` instead of `--value-json`. An option may be written `--name value` or `--name=value`. |
| Python | `set_field(ac_id, field, value, *, evidence, wait_limit_seconds)` and `add_item(ac_id, field, item, *, ...)` | Both return the answer mapping and never raise. |

Inputs the writer does not accept are refused with `refused_input_not_accepted`: an unknown command, an unknown option, an option that belongs to the other command, a missing required option, JSON that does not parse, a `--wait-limit` outside its range, or an extra keyword argument in Python. No input names a record location, a store, a verdict or a protected-field list.

---

## Addressing Rules

| Rule | Behaviour |
|---|---|
| By id only | The store is `docs/acceptance-criteria` at the nearest ancestor-or-self of the working directory. The record is the `*.yaml` file below it whose loaded top-level `id` equals the requested id. |
| No store | Without a store the answer is `refused_unknown_id` (exit 2), `store_root` and `record_path` are null, and the reason reads "no docs/acceptance-criteria store at or above the working directory". |
| No match | No file carries the id: `refused_unknown_id`. A file named for the id that does not load and no other match: `refused_unreadable_record`. |
| Several matches | More than one file carries the id: `refused_duplicate_id`; the reason lists the files. |
| Top-level key only | Only a top-level field of the record can be named. A name that is not a property of the schema is refused with `refused_unknown_field`. A top-level key that appears twice in the file is refused with `refused_duplicate_key`. |
| List replace | `set-field` with a list value replaces the whole list. |
| Add one item | `add-item` appends one item at the end of the list. An item equal to an existing one (types compared, so `1`, `1.0` and `true` differ) is not added: `already_set`. |
| Missing key | A key absent from the record is inserted at the end of the file by either command. `add-item` on an absent or null key creates the list with the one item. |
| Not a list | `add-item` on a field whose value is not a list: `refused_not_a_list`. |
| Value check | A value with a lone surrogate is refused with `refused_value_not_storable`. A value outside the schema enum for the field is refused with `refused_value_not_allowed` and `allowed_values` names the enum. `null` is accepted where the schema allows null. |

---

## Write Guarantees

| Guarantee | Behaviour |
|---|---|
| Byte-exact | Every byte outside the changed lines survives: key order, comments, quoting, blank lines, each line ending (LF or CRLF). |
| Checked before the swap | The changed text is loaded and compared with the old record. Only the named field may differ and it must read back as the requested value, or the answer is `refused_candidate_check`. |
| Original unchanged on failure | The change is written to a dot-prefixed temporary copy beside the record, then swapped in with one rename. A failure before the rename leaves the record byte for byte and removes the copy: `failed_write`. |
| No write when already set | When the field already holds the value (set) or the item (add), nothing is written: `already_set`. |
| Refusal when changed after read | When the record bytes differ from those read earlier, immediately before the rename, nothing is written: `refused_changed_after_read`. |
| Busy refusal | When the per-record lock is not obtained within the wait limit the answer is `refused_busy` and the file is unchanged. |
| Read-back | After the swap the record is read from disk and compared whole with the intended record. A difference answers `not_landed_read_back_mismatch`. The file is left as found on disk, with no rollback. |
| No exception reaches the caller | An unexpected exception becomes `internal_error` with the exception type and message in `reason`, one ERROR line on standard error and no traceback. |

### Wait Limit

| Property | Value |
|---|---|
| Default | 10 seconds |
| Accepted on the command line | A number from 0 to 60 seconds. |
| Accepted in Python | A finite number from 0; booleans are refused. No upper bound. |
| Refusal | Outside the range: `refused_input_not_accepted`. |
| Lock | An operating-system advisory lock per record, in a per-user cache directory outside the store. Locks are released by the system when the holder dies. |
| Environment | The lock directory reads `HOME`, `LOCALAPPDATA` and `XDG_CACHE_HOME`; none of them unlocks a protected field or moves the store. |

### Accepted Residual Risks

- An edit by a tool that bypasses the writer between the pre-swap check and the rename is undetectable (ACS-1800b-3).
- A same-user agent that can read the per-install answer key can forge evidence (ADR-085 section 3.7).

---

## Answer Keys

Every answer carries all fifteen keys, in this order. A key that does not apply is `null` or `[]`. An answer holds no absolute path and no timestamp. The line is printed in one write to standard output with non-ASCII text escaped.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `schema` | string | `"ac_record.answer.v1"` | Answer schema name. |
| `outcome` | string | — | One name from the closed outcome table. |
| `operation` | string or null | `null` | `set_field` or `add_item`; `null` when the command was not recognised. |
| `id` | string or null | `null` | The requested id, echoed in every answer; `null` when the request carried none. |
| `field` | string or null | `null` | The requested field, echoed; `null` when the request carried none. |
| `store_root` | string or null | `null` | `docs/acceptance-criteria`; set once the store is found. |
| `record_path` | string or null | `null` | Record location relative to the store; set once the record is located. |
| `value_before` | any | `null` | Value the field held before; for a mismatch, the value read from disk. |
| `value_after` | any | `null` | Value the field holds after; for a mismatch, the value read from disk. Equal to `value_before` for `already_set`. |
| `reason` | string or null | `null` | `null` for `landed` and `already_set`; otherwise one sentence naming the cause (the outcome name when none was given). |
| `differing_fields` | list of strings | `[]` | Fields whose on-disk value differs from the intended one. |
| `allowed_values` | list or null | `null` | The schema enum, for `refused_value_not_allowed`. |
| `verdict` | object or null | `null` | The done verdict `{eligible, reason, unfinished_children}`, for a done request. |
| `parent` | object or null | `null` | `{outcome, id, path, reason}` for `landed` and `already_set`; see Parent and Stage. |
| `stage` | list of strings | `[]` | For `landed` only: the repository-relative files the commit step stages; see Parent and Stage. |

Refusals carry `store_root` and `record_path` as `null` when raised before the store or record is found: input, field, value and enum refusals come before the store lookup.

### Example

```json
{"schema": "ac_record.answer.v1", "outcome": "landed", "operation": "set_field", "id": "ACS-9-1", "field": "notes", "store_root": "docs/acceptance-criteria", "record_path": "demo/ACS-9-1.yaml", "value_before": "old", "value_after": "new", "reason": null, "differing_fields": [], "allowed_values": null, "verdict": null, "parent": {"outcome": "found", "id": "ACS-9", "path": "demo/ACS-9.yaml", "reason": "parent of ACS-9-1 taken from its id"}, "stage": ["docs/acceptance-criteria/demo/ACS-9-1.yaml", "docs/acceptance-criteria/demo/ACS-9.yaml"]}
```

---

## Outcomes

The closed set has 19 names. A name outside the set is never printed; it is replaced by `internal_error`. Exit statuses: 0 success, 1 internal, 2 ordinary refusal, 3 busy, 4 failed write, 5 mismatch.

| Outcome | Exit | Extra answer parts | What it means and what the caller does |
|---|---|---|---|
| `landed` | 0 | `value_before`, `value_after`, `verdict` (done requests), `parent` (see Parent and Stage) | The change is on disk and read back. Nothing to do. |
| `already_set` | 0 | `value_before`, `value_after` | The record already holds the value. Nothing was written. Treat as success. |
| `refused_input_not_accepted` | 2 | `reason` | The request itself is malformed. Fix the request. |
| `refused_unknown_id` | 2 | `reason` | No record carries the id, or no store is at or above the working directory. Check the id and the working directory. |
| `refused_duplicate_id` | 2 | `reason` | Several files carry the id. Repair the store; retrying does not help. |
| `refused_unknown_field` | 2 | `reason` | The field is not in the AC store schema. Fix the field name. |
| `refused_duplicate_key` | 2 | `reason` | The record repeats a top-level key. Repair the record by hand. |
| `refused_unreadable_record` | 2 | `reason` | The record does not load, or is not a top-level mapping. Repair the record. |
| `refused_value_not_allowed` | 2 | `allowed_values` | The value is outside the schema enum. Choose a listed value. |
| `refused_not_a_list` | 2 | `reason` | `add-item` on a field that is not a list. Use `set-field`. |
| `refused_value_not_storable` | 2 | `reason` | The value cannot be written as UTF-8. Send a different value. |
| `refused_candidate_check` | 2 | `differing_fields` (not for the UTF-8 read-back refusal) | The changed text would alter another field, would not load, or would not read back as given. Nothing was written. Report it; retrying gives the same answer. |
| `refused_changed_after_read` | 2 | `reason` | The record, or for a done request a record in its `covered_by` closure, changed after it was read. Nothing was written. Re-read and retry. |
| `refused_busy` | 3 | `reason` | The lock was not obtained within the wait limit. The file is unchanged. Retry, or raise the wait limit. |
| `refused_no_authority` | 2 | `reason` | A protected field was changed without valid evidence. Obtain a signed grant. |
| `refused_done_proof` | 2 | `verdict` | A request to record `done` without a passing done proof. See Done Refusals. |
| `failed_write` | 4 | `reason` | The record could not be written; the reason names the operating-system cause. The record is unchanged. Retry after the cause is fixed. |
| `not_landed_read_back_mismatch` | 5 | `value_before`, `value_after`, `differing_fields` | The swapped-in record read back differently from the intent. The file is left as found. Inspect the record before any retry. |
| `internal_error` | 1 | `reason` | An unexpected exception, an unusable protected-field list or a missing store. Do not retry unchanged; report the reason. Exit 1 is also returned when the answer itself cannot be printed. |

`reason` is present in every answer except `landed` and `already_set`. The table lists it where it is the only extra part.

---

## Protected Fields

The one protected-field list is `config/ac_record_protected_fields.json`, schema `ac_record.protected_fields.v1`. The writer reads it from its own install location, never from an input or an environment variable. It is not copied here; read the file for its entries. An unreadable, malformed or empty list fails closed: every request answers `internal_error` naming the list.

Each entry has `field`, `values` (`"any"` or a list of values that gate the entry), `requires` and `reason`. The check runs on the value the record will hold, before anything is written, including for an `already_set` outcome.

| `requires` | Evidence that unlocks the entry |
|---|---|
| `requirement_defining_role` | A signed grant of kind `requirement_defining`, from role `product-owner`, `business-analyst`, `it-po` or `person`, channel `atlas`, `terminal` or `graph_stage`. |
| `person_approval` | A signed grant of kind `person_approval`, role `person`, channel `atlas` or `terminal`, carrying a `value` equal to the requested value. |
| `done_proof` | No grant. A passing done verdict obtained by the writer (see Done Refusals). |

A grant is a JSON object whose members `kind`, `record_id`, `field`, `role`, `channel`, `run_id`, `content_sha256`, `issued_at`, `expires_at` and `proof` are strings. A grant is refused with `refused_no_authority` unless all of these hold:

- `proof` is the HMAC-SHA256, over the canonical JSON of every other member, keyed by the per-install answer key.
- `kind`, `record_id` and `field` equal the request (and `value` for a person approval).
- `issued_at` is not in the future, `expires_at` is not past, both carry a time zone, and the lifetime is at most 24 hours.
- `content_sha256` equals the hash of the record's current requirement-defining field values.

The answer key is `.config/leafcutter/answer.key` under the account's home directory from the system account database (POSIX), or `leafcutter/answer.key` under the roaming AppData known folder (Windows). No key: `refused_no_authority`, reason "no person-channel key on this install". The grant is never echoed.

---

## Done Refusals

A gate applies when the changed record would load `work_status` as `done` and does not already. It keys on the loaded value, not on the request text, and no input or environment variable switches it off.

| Cause | Answer |
|---|---|
| The oracle `done_proof.verify_done_eligible` returns not eligible (its reason names failing, skipped or missing tests, unfinished children and so on) | `refused_done_proof`; `reason` is the oracle's reason and `verdict` holds `eligible`, `reason`, `unfinished_children`. |
| The record is a composite and a child is not done and proven under the commit hook's own rule (`_done_proof_composite._unproven_composite_children`), for example a child with a passing tagged test that is still `todo` | `refused_done_proof`; `verdict.unfinished_children` names those children and `reason` begins "children of <id> are not done and proven". |
| No `.git` entry at or above the store | `refused_done_proof`; reason begins "test tree not found". |
| The oracle child gave no JSON answer, an error, a malformed verdict or exited non-zero | `refused_done_proof`; reason begins "proof check error". An unavailable verdict is never a pass. |
| The oracle did not answer within 3090 seconds | `refused_done_proof`; reason begins "proof check error". |
| A record in the target's `covered_by` closure changed between the verdict and the lock | `refused_changed_after_read`. |
| The record changed so that a verdict is now needed but none was obtained | `refused_changed_after_read`. |

The oracle runs in a child process (`<interpreter> -E -s`) with an allowlist environment: `LANG`, `LC_ALL`, `LC_CTYPE`, `TMPDIR`, `TEMP`, `TMP` (plus the Windows system variables on Windows), `HOME` from the account database, `PYTHONNOUSERSITE=1` and a trusted `PATH`. A `landed` done change carries the passing `verdict`. The state moves are drawn in [the work_status state diagram](../architecture/diagrams/c3-045-ac-record-writer-work-status-states.md).

---

## Parent and Stage

A `landed` or `already_set` answer names the record's parent in `parent`, an object with exactly the four keys `outcome`, `id`, `path` and `reason`, taken from the record as it will be after the change. Every other answer carries `parent: null`. The writer only reads the parent: it never writes, locks, stages or commits it.

The parent id is the record's explicit `parent` field when that is a non-empty string, otherwise `ac_parent_id.derive_parent_id(id)`. A missing explicit parent never falls back to the id-derived one.

| `parent.outcome` | When | `id` | `path` | `reason` |
|---|---|---|---|---|
| `found` | The parent id's record is located in the store. | The parent id. | Store-relative path of the parent file. | Where the id came from: "parent of <id> taken from its id" or "… from its explicit parent field". |
| `top_level` | No parent id, and the record's `level` is `L0`. | `null` | `null` | `null` |
| `not_determinable` | No parent id below `L0` (or with no `level`). | `null` | `null` | "The parent of <id> cannot be determined: the id <id> yields no parent and the record does not declare itself top-level (L0)." |
| `not_determinable` | The parent id's record is missing or ambiguous. | The parent id looked for. | `null` | The cause; for an explicit parent it begins "the explicit parent <parent id> has no record". |

```json
{"outcome": "top_level", "id": null, "path": null, "reason": null}
```

```json
{"outcome": "not_determinable", "id": null, "path": null, "reason": "The parent of ACD-1401 cannot be determined: the id ACD-1401 yields no parent and the record does not declare itself top-level (L0)."}
```

These are values of `parent.outcome`, not outcome names of the answer.

`stage` is filled only on `landed`: the repository-relative path of the changed record (`<store_root>/<record_path>`), followed by the parent's path when `parent.outcome` is `found`. It is the list the commit step should stage together; the writer itself runs no `git add` or `git commit`. The sequence from request to staging is drawn in [the change sequence diagram](../architecture/diagrams/c3-048-ac-record-writer-change-sequence.md).

---

## See Also

- [AC Schema](ac-schema.md) — the field list the writer checks `field` against.
- [work_status state diagram](../architecture/diagrams/c3-045-ac-record-writer-work-status-states.md) — transitions and the done guard.
- `docs/acceptance-criteria/ac-store/ACS-1800-honest-record-changes/ACS-1800c-4.yaml` — the criterion this page answers.
- `scripts/ac_store/ac_record.py` — entries, options, addressing and the locked change.
- `scripts/ac_store/_ac_record_answer.py` — the outcome set, exit statuses, the fifteen answer keys, the parent part (`parent_object`) and the stage list (`stage_list`).
- `scripts/ac_store/ac_parent_id.py` — `derive_parent_id`, the parent an id gives.
- `scripts/ac_store/_ac_record_authority.py` — the protected-field list loader and the grant check.
- `scripts/ac_store/_ac_record_done.py` — the done gate and oracle child.
- `scripts/ac_store/_ac_record_guard.py` — lock, wait and atomic swap.
