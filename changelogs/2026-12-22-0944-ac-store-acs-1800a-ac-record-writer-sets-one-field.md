---
title: "AC store: the AC record writer sets one field of one record (ACS-1800a)"
date: "2026-12-22"
time: "09:44"
type: manual
components:
  - ac_store
summary: "Adds scripts/ac_store/ac_record.py and _ac_record_text.py: set_field and add_item (and a set-field / add-item CLI) change one top-level field of one AC record found by its loaded id, keep every other byte, and answer with one JSON mapping that carries the record id. Built for ACS-1800a-1..5 and their -i/-ii constraints, now done. No existing writer is switched over yet."
description: "New writer modules, frozen real-record fixtures under tests/fixtures/ac_record_writer/, the ACS-1800a test files, and four *_via_writer.py copies of known-issue regression tests run against the writer. ACS-1800a-2-i amended: the U+2028 counterexample now sits in BO-202's double-quoted title, because PyYAML cannot load it inside a block scalar."
breaking: false
---

## Entry

First slice of the one trusted AC record writer (ACS-1800). The writer:

- Finds the record by the id it loads, not by file name, and refuses a duplicate id or a
  duplicated top-level key.
- Finds the field through the parsed YAML, so a quoted continuation line at column 0 or a
  U+2028 inside a quoted value does not confuse it.
- Changes only that field's lines. Comments, key order, quoting, blank lines and each
  line's own LF or CRLF ending stay byte for byte. A one-line flow list stays one line;
  column-0 and indented block lists keep their dash layout.
- Re-parses the result before it writes, and answers `landed`, `already_set` or a named
  refusal, always with the record id.

Proof: 145 scoped tests pass on frozen copies of real store records in LF and CRLF. The
fast-lane green and coverage gate passed for all nine requirements. The wrong-version
gate caught all 19 named wrong versions.

Not in this change: atomic replace and locking (ACS-1800b), the honest-answer contract
(ACS-1800c), authority (ACS-1800d), done-proof (ACS-1800e), parent naming (ACS-1800f) and
switching the existing writers over (ACS-1800g).
