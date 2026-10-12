---
title: "ADR-070: Set-Aside Locations Are Declared in Configuration"
description: "check-folder-density sets a folder aside only when it lies at or below a location declared in folder_density.set_aside_locations, matched by whole path components, because a name rule, a string prefix, a folder list, or a path built into the check would each excuse the wrong folders or need an edit for every new feature family."
type: "adr"
status: "active"
created: "2026-10-12"
last_updated: "2026-10-12"
deciders:
  - BrainCandy
  - adr-author
components:
  - commit_guardian
  - ac_store
related_docs:
  - docs/acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133.yaml
  - docs/acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a.yaml
  - docs/acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a-1.yaml
  - docs/acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a-2.yaml
  - docs/acceptance-criteria/guardrail-engine/GE-127-files-stay-workable/GE-127g.yaml
  - docs/known-issues/commit-guardian/open-low-ki-cg-20260909-gate-folder-density.md
  - docs/architecture/adrs/ADR-068-drift-exempt-gets-its-own-result-column.md
  - docs/architecture/components/commit-guardian.md
  - docs/pre-commit-hooks.md
related_code:
  - templates/scripts/commit_guardian/check_folder_density.py
  - templates/scripts/commit_guardian/commit_guardian.json
  - templates/scripts/commit_guardian/config.py
  - templates/scripts/commit_guardian/_set_aside_locations.py
  - templates/scripts/commit_guardian/_drift_exemptions.py
---

# ADR-070: Set-Aside Locations Are Declared in Configuration

## Status

| Field | Value |
|---|---|
| **Status** | Proposed |
| **Date** | 2026-10-12 |
| **Author** | adr-author (for ticket GE-133a-1, on BrainCandy's decision dec-e34583d93c00584f) |
| **Supersedes** | None |

---

## Context

`check-folder-density`
(`templates/scripts/commit_guardian/check_folder_density.py`) refuses a commit that
pushes a folder past 15 countable files (markdown files and `__init__.py` are not
counted). A folder that was already over the limit at the parent revision may keep
growing and only gets a warning. Until recently that comparison read the index, which
already held the commit's own additions, so a crossing was never refused
([KI-CG-20260909](../../known-issues/commit-guardian/open-low-ki-cg-20260909-gate-folder-density.md)).
The check now compares against the parent revision, so the refusal can actually happen.
The first store folder to cross after that fix was refused:
`docs/acceptance-criteria/build-orchestration/BO-3800-refusal-summons-specialist/` grew
from 15 to 19 records on 2026-10-09, and the commit had to skip the check.

The fix was correct, but the store was never meant to be judged by this check. The
acceptance-criteria store is flat by design: one folder per feature family, and every
tool that reads it walks it from the top. Nobody browses it by hand. Measured on
2026-10-09: 170 store folders hold a countable file, 114 of them are already over 15,
and the other 56 will each hit the BO-3800 refusal when they cross. The decision
kernel's record store, `docs/decisions/`, has the same shape: one file per decision,
read and written by tools.

BrainCandy decided on 2026-10-09 to set the store aside openly, not silently. On
2026-10-12 (dec-e34583d93c00584f) he approved the GE-133 tree and added
`docs/decisions/` as a second set-aside location. The acceptance criteria are
[GE-133](../../acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133.yaml)
(goal),
[GE-133a](../../acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a.yaml)
(L1),
[GE-133a-1](../../acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a-1.yaml)
(which folders are set aside; this ADR's originating ticket,
`tickets/00_inbox/epics/EPIC-OnlyTheLocationTheConfigurationDeclares/01_TICKET-20261012-GE-133a-1.md`)
and
[GE-133a-2](../../acceptance-criteria/guardrail-engine/GE-133-directories-stay-findable/GE-133a-2.yaml)
(how a set-aside folder is reported).

The design follows
[GE-127g](../../acceptance-criteria/guardrail-engine/GE-127-files-stay-workable/GE-127g.yaml),
which sets generated documents aside from the doc-length limit. GE-127g uses a key
called `set_aside_locations`, holding a list of objects that each have a `path` and a
non-blank `ground`. GE-127g has not been built yet. The same configuration file
already has grounded exemption registries with a fixed wording for a missing ground
(`_drift_exemptions.py` prints `reason=no ground stated`; see
[ADR-068](ADR-068-drift-exempt-gets-its-own-result-column.md) for that registry).

### Why the obvious fixes are wrong

- `excluded_dirs` skips a directory **by name at any depth**. Adding
  `acceptance-criteria` to it would also skip `templates/acceptance-criteria/` (the
  template the installer ships) and `leafcutter-web/fixtures/docs/acceptance-criteria/`.
  It would also give no ground and print no report.
- A plain string-prefix test puts `docs/acceptance-criteria-archive/` inside
  `docs/acceptance-criteria/`.
- Listing the over-limit folders one by one fails the next time a new feature family
  is created.
- Building the path into the check means nobody can review it in configuration, and
  every project would get this repository's layout.

What happens when the declaration cannot be read also matters. If it silently
excused everything, one typo would switch the check off for the whole repository. If
it silently behaved as though nothing was declared, the author would never learn that
the declaration had been lost.

---

## Decision

1. **The declaration MUST live in `folder_density.set_aside_locations`.** It sits in
   `templates/scripts/commit_guardian/commit_guardian.json`, next to
   `max_files_per_folder` and `excluded_dirs`. No new configuration file will be
   created. The value MUST be a list of objects, each with a repo-relative directory
   `path` and a non-blank `ground` string. No other key on an entry is read. In
   particular, no per-location size bound is honoured: BrainCandy dropped that bound on
   2026-10-12 because the store's tree limits already cap growth. The shipped
   declaration MUST contain exactly these two entries:
   - `docs/acceptance-criteria/`, with the ground: "Holds acceptance-criteria records
     that tools read and write and nobody navigates by hand. It is flat by design, one
     folder per feature family, and its folders are bounded by the AC store's tree
     limits rather than by a file count."
   - `docs/decisions/`, with the ground: "Holds kernel decision records, one file per
     decision, written and read by the kernel's publish, index and precedent tools;
     people review records in PRs, not by browsing the folder."

2. **Only the declaration decides which locations are set aside.**
   - No path MUST be built into `check_folder_density.py`.
   - `config.py` MUST NOT supply a default for `set_aside_locations`. It MUST pass the
     raw value through, with a dedicated "absent" sentinel that is neither `None` nor
     `[]`. That way a missing key reaches the check as absent. A JSON `null` is an
     invalid declaration (§4b), not a missing one.
   - Adding a feature folder under a declared location MUST NOT need an edit to any
     file.
   - The check MUST NOT write to its configuration.

3. **Containment MUST be tested by whole path components.**
   - Normalise the declared path by removing one optional trailing `/`.
   - A folder is set aside when the declared path's components match the leading
     components of the folder's repo-relative path, compared case-sensitively as
     tuples. They MUST NOT be compared as rendered strings, because
     `str(Path(...))` uses backslashes on Windows.
   - Every entry names a directory. GE-127g's rule that a path without a trailing `/`
     means one exact document does not apply here.
   - Matching MUST NOT use a directory name at any depth, and MUST NOT use a plain
     string prefix.
   - If several declared locations contain a folder, the deepest one supplies the
     ground. Between equally deep entries, the first one listed wins.
   - `excluded_dirs` keeps its current members and MUST NOT gain `acceptance-criteria`.

4. **The declaration is read into exactly one of four states, and each is reported
   differently.**
   - **(a) absent.** The key is missing. Every folder is judged. The output MUST
     include a statement containing *could not be read*, the path of the
     configuration file actually loaded (the deployed copy `config.py` resolved, not
     the template), and the key `folder_density.set_aside_locations`.
   - **(b) malformed.** Any of the following makes the declaration malformed:
     - the value is not a list;
     - an entry is not an object;
     - a `path` is missing, not a string, empty, absolute, or contains a `..`
       component;
     - a `path` names the repository root (`.`, `./` or `/`);
     - a `ground` is missing, not a string, or blank.

     Every folder is judged. The output MUST include a statement containing *could
     not be interpreted* that names each offending entry as written, with its reason.
     A missing ground MUST use the wording `no ground stated`. **One bad entry voids
     the whole declaration.** Unlike `_drift_exemptions.py`, the valid entries are not
     honoured either.
   - **(c) empty.** The value is `[]`. Every folder is judged. The output MUST NOT say
     that the declaration could not be read or interpreted.
   - **(d) ok.** The valid entries are used for containment (§3).

   The declaration is read once per run, before folders are classified. The (a) and
   (b) statements MUST appear on every run that classifies at least one folder,
   whether the run passes or is refused.

5. **The state of the declaration MUST NOT decide the exit status.** The check exits 1
   if and only if a judged folder newly crosses the limit, exactly as it does now.
   - States (a) and (b) MUST NOT take the component's fail-open path for internal
     errors, and MUST NOT exit 0 early. This check can still judge, so GE-127's
     convention for a check that cannot judge does not apply.
   - A declaration problem MUST NOT turn a passing run into a refusal by itself.
   - This ADR does not change what happens when `commit_guardian.json` cannot be
     loaded at all. `load_config` keeps its current behaviour.

6. **One result per run is the contract that GE-133a-2 consumes.** The parser MUST
   return:
   - `state`: one of `absent`, `malformed`, `empty` or `ok`;
   - the configuration file path and key it looked in;
   - for `malformed`, the offending entries as written;
   - for `ok`, the honoured entries as `(path, ground)`, where `path` is a POSIX
     repo-relative directory with no trailing slash and `ground` is non-blank.

   For each folder, membership is answered as `(set_aside: bool, ground: str | None)`.
   GE-133a-2's reporting MUST use this result. It MUST NOT re-read the configuration
   or work out membership again.

7. **A set-aside folder is never judged.** It MUST NOT count towards a refusal, and
   MUST NOT appear as a pre-existing-density warning. Every folder the commit touches
   is either judged or set aside, never both. How set-aside folders are reported, and
   how the two counts are stated, is decided by GE-133a-2.

8. **Each check keeps its own list, and there is one parser.**
   - `folder_density.set_aside_locations` and `doc_length.set_aside_locations`
     (GE-127g) are separate. Neither check reads the other's list. A location set
     aside from one standard is not thereby set aside from the other.
   - Parsing and validation (§4) MUST be written as a function that takes the name of
     the configuration section, with no density-specific matching inside it.
   - The second check that needs it MUST reuse it, moving it into a `_`-prefixed
     helper module in `templates/scripts/commit_guardian/` if it is not already in
     one. A second parser for this key shape MUST NOT be written.

9. **Deciding whether a folder is set aside MUST be pure path computation** over the
   folders the check already collects. It MUST NOT add a git subprocess, per folder or
   per run.

---

## Consequences

### Positive

- The BO-3800 refusal ends for every store family, including the 56 still at or below
  15 and any family not yet created, without an edit to the declaration or a skipped
  check.
- Which locations are set aside, and why, is one reviewable entry in configuration,
  stated with its ground. It is not hidden in code or in a name list.
- Source and test folders that share the store's name, or the first characters of its
  path, are still judged.
- A lost or broken declaration is announced, and it fails strict: every folder is
  judged.
- One configuration file uses one shape for a set-aside. GE-127g gets a parser to
  reuse instead of writing a second one.

### Negative

- The rule works on location only. A source or test folder placed *beneath* a declared
  location would be set aside along with it. GE-133a's notes leave this question open.
  A rule that classifies directories as source or test needs its own record.
- Two lists with the same key name now sit in two sections of one file. An author can
  add an entry to the wrong section and set a location aside from the wrong standard.
- Voiding the whole declaration on one bad entry means a single typo puts every store
  folder back under the check. The next store family to cross 15 is then refused until
  the entry is fixed. This is deliberate, but it makes a small mistake loud.
- Neighbouring registries in the same file now handle a groundless entry differently.
  The drift registry drops that one entry; this declaration drops all of them. A
  reader who knows one registry will expect the wrong behaviour from the other.
- Nothing checks that a ground is true. The entry's honesty depends on review.
- The shipped entries describe this repository's layout. In a project whose stores
  live elsewhere they match nothing, so everything is judged. That is strict, not
  silent, but that project must edit its own declaration to get the benefit.

### Operational

- Edit only `templates/scripts/commit_guardian/`. `scripts/commit_guardian/` and
  `.leafcutter/` are build outputs, and the change takes effect only after a build
  deploys it.
- The 114 store folders already over the limit now produce pre-existing-density
  warnings. After this change they are set aside instead, and reported as GE-133a-2
  describes.
- Tests MUST drive a real `git commit` in a scratch repository. Its hook runs the
  *deployed* check copied from the `shared_reference_layout` fixture
  (`@pytest.mark.shared_layout_reader`), and the declaration is varied only in the
  scratch copy. Checking that the key is present in configuration proves nothing.
- `docs/pre-commit-hooks.md` needs a `check-folder-density` entry describing this.
  GE-133a-2 owns that entry, and the file is at 292 of its 300-line limit.
- This ADR starts at **Proposed**. It becomes binding when it is promoted to Accepted.

---

## Alternatives

- **Add `acceptance-criteria` to the name-matched `excluded_dirs` list.** Rejected. A
  name rule at any depth also skips `templates/acceptance-criteria/` and every
  test-data copy of the store, so it makes source and test folders easier to crowd,
  which GE-133 forbids. It also sets folders aside with no ground and no report.
- **List the over-limit store folders individually.** Rejected. This fixes BO-3800
  only. Each of the 56 smaller families, and every family not yet created, hits the
  same refusal when it crosses 15. The declaration would need an edit for every new
  family, which GE-133a-1's first arm rules out.
- **Build `docs/acceptance-criteria/` into the check.** Rejected. Nobody could review
  or change the location without a code change. Every project would get this
  repository's layout, and the declaration would be ignored.
- **Match by plain string prefix.** Rejected. `docs/acceptance-criteria-archive/`
  starts with the declared text but is not inside the store, so it would escape the
  check. Only comparing whole components keeps the two apart.
- **Treat an absent or malformed declaration as empty, or default it to `[]` in
  `config.py`.** Rejected. Judging stays strict, but the author is never told that
  the declaration was lost, so a deleted key or a typo goes unnoticed. A default in
  `config.py` would also make "absent" impossible to observe.
- **Treat an absent or malformed declaration as "set everything aside", or exit 0.**
  Rejected. One broken entry would switch off the check for the whole repository
  without anyone noticing, which is exactly the silent exemption GE-133 exists to
  prevent.
- **Honour the valid entries and drop only the bad one, as `_drift_exemptions.py`
  does.** Rejected. A partly honoured declaration keeps commits passing, so the "could
  not be interpreted" line appears only on successful runs that nobody reads, and the
  broken entry stays forever. Voiding the whole declaration turns the mistake into a
  refusal the next time a declared location crosses the limit.
- **Refuse the commit whenever the declaration cannot be read or interpreted.**
  Rejected. Every commit would be refused, even one that touches no crowded folder,
  over a configuration problem that loses nothing (everything is already judged). It
  would also mix up "this commit crowds a folder" with "this configuration is broken"
  in one exit status.
- **Use one `set_aside_locations` list for both doc-length and folder-density.**
  Rejected. The two standards measure different things (lines per document versus
  files per folder) and match differently. GE-127g treats a path without `/` as one
  exact document. With one list, adding a document-length entry would silently widen
  the density set-aside.
- **Put set-aside declarations in their own configuration file.** Rejected. That would
  be a third place expressing the same kind of decision, which is the drift GE-127g's
  notes rule out. Readers already look in `commit_guardian.json` for this check's
  limit and exclusions.
- **Give each set-aside location a size bound.** Rejected by BrainCandy on 2026-10-12.
  The AC store's tree limits already cap how far a family can grow, so a second bound
  would add another number to keep in sync and nothing else.

---

## References

- Ticket: `tickets/00_inbox/epics/EPIC-OnlyTheLocationTheConfigurationDeclares/01_TICKET-20261012-GE-133a-1.md`
  (GE-133a-1). Sibling: `02_TICKET-20261012-GE-133a-2.md` (GE-133a-2, reporting).
- User decision: dec-e34583d93c00584f (BrainCandy, 2026-10-12, "Build GE-133, both
  stores").
- Acceptance criteria: GE-133, GE-133a, GE-133a-1, GE-133a-2. The model is GE-127g.
  The precondition is GE-120h-3 (the check runs on an ordinary commit). GE-120h-5 owns
  refusal wording and is out of scope here.
- Known issue: KI-CG-20260909 (why the crossing refusal became reachable).
- Code: `templates/scripts/commit_guardian/_set_aside_locations.py`
  (`parse_declaration`, `is_set_aside`, `print_declaration_status`, `ABSENT`; section-name
  parameter, so GE-127g reuses it), `templates/scripts/commit_guardian/check_folder_density.py`
  (`count_files_per_folder`, `_classify_folders`, `main`),
  `templates/scripts/commit_guardian/config.py` (`_get`, `load_config`),
  `templates/scripts/commit_guardian/commit_guardian.json` (`folder_density`), and
  `templates/scripts/commit_guardian/_drift_exemptions.py` (the `no ground stated`
  wording).
