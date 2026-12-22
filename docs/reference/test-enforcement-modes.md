---
title: "Reference: Test Enforcement Modes"
description: "Lookup for the three test-gate enforcement modes, the settings that select one, the order the settings are read, and what each mode does to a pytest run."
type: reference
status: active
created: 2026-12-22
last_updated: 2026-12-22
components:
  - testing_quality
  - ac_store
related_docs:
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100e.yaml
  - docs/acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100e-2.yaml
  - docs/reference/false-green-mechanisms.md
---

# Test Enforcement Modes

Lets a maintainer promoting test enforcement look up which setting selects which mode and what changes in a pytest run when the mode is switched.

The mode is read by the pytest plugin `scripts.ac_store.pytest_ac_enforcement`, once per session. The plugin is loaded in this repository through the `-p` entry in `pytest.ini` `addopts`. It is not yet shipped to consumer installs: `pytest_ac_enforcement.py` and `enforcement_mode.py` exist under `scripts/ac_store/` but not under `templates/scripts/ac_store/` or the deployed `.leafcutter/scripts/ac_store/`. The `commit_guardian.json` key and the environment variables below are read by the plugin only.

---

## Modes

| Mode | Failing test covering a not-done AC | Failing test covering a done AC | Run exit status |
|---|---|---|---|
| `report-only` | Reported as `FAILED`. | Reported as `FAILED`. | A tests-failed exit (code 1) is rewritten to success (code 0). |
| `exclude-unbuilt` | Masked: reported as `XFAIL`, with a per-test line and an end-of-session summary. | Reported as `FAILED`; never masked. | Failed when any unmasked test fails. |
| `blocking` | Reported as `FAILED`, with an `AC-ENFORCEMENT [STRICT]` line. | Reported as `FAILED`; never masked. | Failed when any test fails. |

Common to all modes:

- A done AC is an AC whose `work_status` is `done`. A `# covers:` tag naming an AC absent from the store is enforced like a done AC.
- Only a failed assertion in the test body is eligible for masking. Any other exception, a failure in setup or teardown, and a test with no `# covers:` tag are never masked.
- The plugin changes only the exit status in `report-only`. Exit codes other than tests-failed (for example an interrupted run or a usage error) are left unchanged.
- A test that carries an `xfail` marker, calls `pytest.xfail()` or has an unconditional `skip` marker, and covers a done AC, is reported as `FAILED` in every mode.

### Mode details

| Mode | Plugin behaviour |
|---|---|
| `report-only` | Masks nothing. Every result is shown as it ran. `pytest_sessionfinish` sets the exit status to success when it equals tests-failed. This is the default when nothing is configured. |
| `exclude-unbuilt` | Rewrites a failing assertion in a test covering a not-done AC to pytest's xfail shape (`outcome` skipped plus `wasxfail`). Each rewrite prints `AC-ENFORCEMENT [MASKED FAILURE]` and is counted in the `AC ENFORCEMENT: MASKED FAILURES` summary. |
| `blocking` | Masks nothing. Each unmasked not-done-AC failure prints `AC-ENFORCEMENT [STRICT]`. The exit status is not rewritten. |

### Interaction with `AC_ENFORCE_STRICT`

| `AC_ENFORCE_STRICT` | `report-only` | `exclude-unbuilt` | `blocking` |
|---|---|---|---|
| Unset or falsy | As described above. | As described above. | As described above. |
| Truthy (`1`, `true`, `yes`, `on`, case-insensitive) | No effect on the exit status: it is still rewritten to success. | Masking is disabled; behaves as `blocking`. | No change. |

---

## Selecting the Mode

| Source | Setting | Precedence |
|---|---|---|
| Environment variable | `LEAFCUTTER_TEST_ENFORCEMENT_MODE` | 1 (highest) |
| Guardian config | `testing_quality.enforcement_mode` in `commit_guardian.json` | 2 |
| Built-in default | `report-only` | 3 |

### Settings

| Setting | Type | Default | Description |
|---|---|---|---|
| `LEAFCUTTER_TEST_ENFORCEMENT_MODE` | string | unset | When set (including to an empty string), its value is validated and used; the config file is not read. |
| `testing_quality.enforcement_mode` | string | absent | Mode read from the guardian config when the environment variable is unset. A missing file, a missing `testing_quality` object, a missing key or a `null` value resolves to `report-only`. |
| `LEAFCUTTER_COMMIT_GUARDIAN_CONFIG` | path | unset | Overrides which guardian config file is read. When unset, the first existing of `scripts/commit_guardian/commit_guardian.json` and `templates/scripts/commit_guardian/commit_guardian.json` is used. |
| `AC_ENFORCE_STRICT` | string | unset | Disables masking in `exclude-unbuilt`; see the interaction table above. |

### Valid values

| Value | Meaning |
|---|---|
| `report-only` | Show everything, block nothing. |
| `exclude-unbuilt` | Mask failures of tests covering not-done ACs. |
| `blocking` | Mask nothing. |

An unrecognized value, or a guardian config file that cannot be read or parsed, raises `EnforcementModeError` naming the three valid modes. The plugin turns it into a pytest usage error and the session aborts; the resolver never falls back to another mode.

The shipped `commit_guardian.json` template sets `testing_quality.enforcement_mode` to `exclude-unbuilt`. A run that finds that file therefore resolves to `exclude-unbuilt`, not to the built-in default; the default applies only when no setting is found.

---

## What Changes When the Mode Is Switched

The mode is the only difference between the runs below; the suite and the AC store are the same. Each row describes a suite with one failing test covering a not-done AC.

| Switch | Failing test | Exit status |
|---|---|---|
| `report-only` to `exclude-unbuilt` | `FAILED` becomes `XFAIL` with a masked-failure line and summary. | Success stays success. |
| `report-only` to `blocking` | `FAILED` stays `FAILED`. | Success (0) becomes failure (1). |
| `exclude-unbuilt` to `blocking` | `XFAIL` becomes `FAILED`. | Success becomes failure (1). |
| `blocking` to `exclude-unbuilt` | `FAILED` becomes `XFAIL`. | Failure becomes success. |
| `blocking` or `exclude-unbuilt` to `report-only` | Reported as `FAILED`. | Failure becomes success. |

A failing test covering a done AC is `FAILED` in all three modes. It fails the run in `exclude-unbuilt` and `blocking`.

### Examples

Set the mode for one run:

```bash
LEAFCUTTER_TEST_ENFORCEMENT_MODE=blocking python -m pytest
```

Set the mode in the guardian config:

```json
{
  "testing_quality": {
    "enforcement_mode": "blocking"
  }
}
```

---

## See Also

- [False-green mechanisms](false-green-mechanisms.md) — catalogue of ways a green check can pass without the work happening.
- [TQ-100e](../acceptance-criteria/testing-quality/TQ-100-trustworthy-test-gate/TQ-100e.yaml) — the staged-rollout requirement this page documents.
- `scripts/ac_store/enforcement_mode.py` — mode resolver, valid values and default.
- `scripts/ac_store/pytest_ac_enforcement.py` — the plugin that applies the mode to a run.
- `templates/scripts/commit_guardian/commit_guardian.json` — the shipped `testing_quality` section.
