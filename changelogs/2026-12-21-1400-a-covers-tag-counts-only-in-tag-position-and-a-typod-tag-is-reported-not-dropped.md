---
title: A covers tag counts only in tag position, and a typo'd tag is reported, not dropped
date: "2026-12-21"
time: "14:00"
type: manual
components: 
  - testing_quality
  - ac_store
summary: "The done-proof tag reader ignores covers text inside string literals and reports a real tag whose value is not an id as a malformed tag."
description: "Fast-lane build of TQ-100b-4 (branch fastlane/tq-100b-4). Built acceptance criteria: TQ-100b-4-i, TQ-100b-4-ii; closes TQ-100b-4. Files modified: scripts/ac_store/test_enforcement.py, scripts/ac_store/_done_proof_tag_scan.py, scripts/ac_store/done_proof.py."
breaking: false
---

## Entry

- The done-proof reader parses each test file once. A covers marker counts only in a real comment
  (above the test or before its first statement) or in a docstring whose leading content is the
  marker. Covers text inside a string literal, such as fixture input to a tagging test, is no
  longer a tag.
- A real tag in tag position whose value is not shaped like an id (`# covers: TODO`, a typo after
  a valid id on a comma line, a bare `# covers:`) is reported in the verdict's new
  `malformed_tags`, separate from `dangling_tags`. It does not change `eligible`.
- A test file that cannot be parsed or read is listed in the new `unscannable_files` instead of
  reading as "no tags".
- Known gap, filed as KI-TQ-20261221-tag-readers-disagree-on-literal-and-docstring-text: the
  other three covers readers are not position-aware yet, the parity check cannot see that, and
  TypeScript tags are unchanged.
