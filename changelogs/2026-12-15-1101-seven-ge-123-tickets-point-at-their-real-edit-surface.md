---
title: "Seven more GE-123 tickets point at the file their requirement says to change"
date: "2026-12-15"
time: "11:01"
type: manual
components:
  - commit_guardian
  - security_scanner
summary: "On 2026-08-31 (#657) ten GE-123 requirement records gained a declared edit surface, but the tickets generated from them before that were never regenerated. Only GE-123d-3 was fixed (#1493). The other seven open ones still sent a coder to the wrong place: GE-123d-2, GE-123d-4, GE-123d-5 and GE-123c-3 listed no file at all, GE-123d-4-i listed the fenced known-issues register as the file to edit, and GE-123a-2 and GE-123a-3 listed three bare directories. Each is regenerated with generate_ticket_from_ac.py --dry-run against its current record, the same way #1493 regenerated GE-123d-3. Also removes the duplicate changelog entry #1494 added for GE-123d-4/-5, a change #1493 had already shipped and recorded."
description: "Tickets 03 (GE-123a-2), 04 (GE-123a-3), 16 (GE-123c-3), 22 (GE-123d-2), 24 (GE-123d-4), 25 (GE-123d-4-i), 27 (GE-123d-5) in EPIC-SuppressionNarrowsNeverDisables. From the generator: files_touched now names templates/skills/security-scanner/scripts/scan_secrets.py (03, 04, 16), templates/scripts/commit_guardian/check_secrets.py (24, 25, 27) or both (22); depends_on gains 01 (04), 21 (22) and 22 (24, 27); a Files Touched section; implementation_files on every test; the modifies doc_link in the documentation-expert contract; frontend-coder, sql-coder and user-surface-smoker as not_needed; and on 25 the implementation note names the register instead of giving its path. Kept from the old tickets, as #1493 did: created stays 2026-08-31, and the documentation-expert doc target stays templates/skills/security-scanner/SKILL.md where the generator picked a code file. The architect-review sign-offs and comments on 24 and 27 are untouched. Deletes changelogs/2026-12-15-0857-ge-123d-4-and-5-architect-review-sign-offs-carried-over.md. No code, AC record or test changed."
commits:
breaking: false
---

## Entry

Seven tickets in the suppression epic now name the file their requirement says to change.
They were written before their requirements declared that file, and were never updated. So
some named no file at all, one named a document the requirement forbids editing, and two
named whole directories. A coder or a scope check reading them would have been pointed the
wrong way. Each ticket is rebuilt from its current requirement. Reviews and dates already
on them are kept.
