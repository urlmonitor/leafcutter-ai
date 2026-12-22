"""
MODULE: unit_tests/prompt_assembly/_bo_2000g_3_frozen.py
COVERS: BO-2000g-3 (pre-correction arm) and BO-2000g-4-i (pre-correction python-coder variants).

GOAL: Frozen copies of the templates' example text as it stood on 2026-11-16, before
    BO-2000g-1 and BO-2000g-2 corrected it. They are test data only: the live templates are
    never read here, and no history is checked out. The four named examples are copied
    verbatim (python-coder.md ~:332, test-writer.md ~:273, commit.md ~:302, signoff SKILL.md
    section 6.2 ~:895), each with its surrounding fence so the lint's extent rule meets the
    same layout the real file has.
"""

from __future__ import annotations

PYTHON_CODER_BODY = [
    "red_baseline_results:",
    "  - test_name: test_foo_raises_on_empty_input",
    "    result: green",
    "  - test_name: test_bar_returns_correct_shape",
    "    result: green",
]

PYTHON_CODER_TEXT = (
    "### Sign-off: document which red_baseline tests you turned green\n"
    "\n"
    "Your sign-off comment SHOULD document which tests moved from red to green:\n"
    "```\n"
    "### YYYY-MM-DD HH:MM — python-coder (status: ok)\n"
    + "\n".join(PYTHON_CODER_BODY)
    + "\n```\n"
)

TEST_WRITER_TEXT = (
    "**Non-code ticket** (no coder agent is `needed`): skip immediately.\n"
    "\n"
    "1. Write zero test files.\n"
    "2. Append this comment to `## Comments`:\n"
    "   ```\n"
    "   ### YYYY-MM-DD HH:MM — test-writer (status: ok)\n"
    "   no production-code agent in this ticket — no tests required (non-code ticket)\n"
    "   ```\n"
    "3. Sign off `agents.test-writer: signed_off` and stop.\n"
)

COMMIT_TEXT = (
    "With a `ticket_path`, append a single audit entry to the ticket's `## Comments`\n"
    "section using the parser-strict heading schema from the `signoff` skill (§3):\n"
    "\n"
    "```\n"
    "### YYYY-MM-DD HH:MM — commit (status: ok)\n"
    'Auto-authorized commit gate: subject "<commit subject>"; files: <the explicit file list>.\n'
    "```\n"
)

SIGNOFF_FAILED_PATH_TEXT = (
    "### §6.2 Failed path with blocker\n"
    "\n"
    "```markdown\n"
    "## Comments\n"
    "### 2026-05-08 15:12 — python-coder (status: ok)\n"
    "Implemented procedure_populate_features per spec §4. Tests green.\n"
    "\n"
    "### 2026-05-08 15:25 — pr-reviewer (status: blocker)\n"
    "procedure_populate_features.sql:142 uses `WHERE last_evaluated > NOW()` but the fix in commit e41ff33 "
    "requires `>= NOW() - INTERVAL '1 year'`. This is a regression.\n"
    "```\n"
)

# The four named examples: (tree-relative file, text, the heading text the lint must name).
NAMED_EXAMPLES = (
    ("agents/python-coder.md", PYTHON_CODER_TEXT, "### YYYY-MM-DD HH:MM — python-coder (status: ok)"),
    ("agents/test-writer.md", TEST_WRITER_TEXT, "### YYYY-MM-DD HH:MM — test-writer (status: ok)"),
    ("agents/commit.md", COMMIT_TEXT, "### YYYY-MM-DD HH:MM — commit (status: ok)"),
    ("skills/signoff/SKILL.md", SIGNOFF_FAILED_PATH_TEXT, "### 2026-05-08 15:25 — pr-reviewer (status: blocker)"),
)

# BO-2000g-4-i: the two pre-correction python-coder variants (the heading is filled by the caller).
FEEDBACK_ID_LINE = "feedback-id: fb_2026-05-08_aa112233"
VARIANT_A_BODY = list(PYTHON_CODER_BODY)
VARIANT_B_BODY = [*PYTHON_CODER_BODY[:2], FEEDBACK_ID_LINE, *PYTHON_CODER_BODY[2:]]
