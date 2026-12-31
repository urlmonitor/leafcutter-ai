/**
 * A run a person signed off by hand is labelled as such, on the run screen and
 * on its own page, and is not shown as waiting.
 *
 * covers: BO-4600f-5
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  WAITING,
  endInstall,
  itemWith,
  listEntry,
  newInstall,
  openRun,
  openRunScreen,
  pageText,
  textOf,
  waitingRun,
} from "../bo-4600g-3/support";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

const SIGNED_OFF = {
  marked_at: "2026-12-30T09:00:00Z",
  reason: "Finished by hand and merged.",
  requirement: "DK-900d-1-ii",
  pull_request: "#1700",
  commit: "abc1234",
};

const OLD_REASON = "Step commit failed (error): Retry the hook.";

/**
 * A signed-off run whose answer still carries everything that would show without the page's own
 * guards: a waiting line, a question, an old reason and a failed step count.
 */
function signedOff(over: Record<string, unknown> = {}) {
  return {
    ...waitingRun(),
    reason: { code: "hook_failed", text: OLD_REASON },
    failed_leaf_count: 1,
    list_section: "finished",
    signed_off: SIGNED_OFF,
    ...over,
  };
}

describe("BO-4600f-5: a run signed off by hand", () => {
  it("test_row_says_signed_off_without_waiting_line_old_reason_or_failed_steps", async () => {
    // covers: BO-4600f-5
    stub.reply(["list"], { stdout: { runs: [listEntry(signedOff())] } });
    await openRunScreen();

    const row = textOf(itemWith(WAITING));
    expect(row).toContain("Signed off by hand");
    expect(row).not.toMatch(/waiting_human|Waits for|What it waits for|failed/);
    expect(row).not.toContain(OLD_REASON);
    expect(stub.calls()).toEqual([["list"]]);
  });

  it("test_row_without_waiting_line_is_not_asked_what_it_waits_for", async () => {
    // covers: BO-4600f-5
    stub.reply(["list"], { stdout: { runs: [listEntry(signedOff({ waiting_for: null, waiting_on: null }))] } });
    await openRunScreen();

    expect(textOf(itemWith(WAITING))).not.toMatch(/What it waits for/);
    expect(stub.calls()).toEqual([["list"]]);
  });

  it("test_run_page_shows_reason_proof_recorded_state_and_old_reason", async () => {
    // covers: BO-4600f-5
    stub.reply(["status", WAITING], { stdout: signedOff() });
    await openRun(WAITING);

    const text = pageText();
    for (const part of ["Signed off by hand", SIGNED_OFF.reason, "DK-900d-1-ii", "#1700", "abc1234", OLD_REASON]) {
      expect(text).toContain(part);
    }
    expect(text).toMatch(/recorded state[^.]*waiting_human/i);
    expect(text).not.toMatch(/Waits for|Open question|is unavailable/);
  });

  it("test_signed_off_decision_run_without_question_is_not_called_unavailable", async () => {
    // covers: BO-4600f-5
    stub.reply(["status", WAITING], { stdout: signedOff({ pending_interactions: [] }) });
    await openRun(WAITING);

    expect(pageText()).not.toMatch(/is unavailable/);
  });

  it.each([
    ["no marked_at", { ...SIGNED_OFF, marked_at: undefined }],
    ["a blank marked_at", { ...SIGNED_OFF, marked_at: " " }],
    ["a blank reason", { ...SIGNED_OFF, reason: " " }],
  ])("test_unusable_sign_off_shows_the_run_as_it_is: %s", async (_name, unusable) => {
    // covers: BO-4600f-5
    stub.reply(["list"], { stdout: { runs: [listEntry(signedOff({ signed_off: unusable }))] } });
    await openRunScreen();

    const row = textOf(itemWith(WAITING));
    expect(row).toContain("waiting_human");
    expect(row).not.toContain("Signed off by hand");
  });
});
