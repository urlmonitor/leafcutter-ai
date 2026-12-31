/**
 * BO-4600f-4 - the parts of one row: workspaces, the criteria line, failed
 * steps, the restartable marker, priority none and no workspace.
 *
 * covers: BO-4600f-4
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import { hasToken, rowOf } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRunScreen, textOf, type Json } from "../bo-4600g-3/support";
import {
  BROKEN,
  BUILDING,
  HOSTED,
  HUB,
  NOT_RESTARTABLE,
  OLD,
  RESTARTABLE,
  entries,
  serveReal,
} from "./real-runs";

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  stub = newInstall();
});
afterEach(() => endInstall(stub));

/** The screen over the recorded entries after `change` has altered them. */
async function screenWith(change: (by: (id: string) => Json) => void = () => {}) {
  const runs = entries();
  change((id) => runs.find((r) => r.run_id === id)!);
  serveReal(stub, runs);
  const { container } = await openRunScreen();
  return {
    text: (id: string) => textOf(rowOf(container, id)),
    /** Row text without the run's own reason. */
    bare: (id: string) => {
      const reason = runs.find((r) => r.run_id === id)!.reason?.text;
      const text = textOf(rowOf(container, id));
      return reason ? text.split(reason).join(" ") : text;
    },
  };
}

const NO_WORKSPACE = /\b(no|without( a)?) workspace\b/i;
const ANY_ACS = /\bBuild ACs\b|\d\s*(of|\/)\s*\d+\s*ACs\b/i;
const ANY_FAILED_STEPS = /\bsteps? failed\b|\bfailed steps?\b/i;

describe("BO-4600f-4: what one row shows", () => {
  it("test_workspace_without_a_state_reads_unknown_with_its_reason", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    const view = await screenWith((by) => {
      by(RESTARTABLE).workspaces[0].state = null;
      by(RESTARTABLE).workspaces[0].state_reason = "workspace maker did not answer";
    });
    const text = view.text(RESTARTABLE);
    expect(text).toMatch(/\bac\b\W{0,4}unknown\b/);
    expect(text).toContain("workspace maker did not answer");
    expect(text).not.toMatch(/\bcleared\b/i);
    expect(text).not.toMatch(NO_WORKSPACE);
    expect(view.text(BUILDING), "control: a known state").toMatch(/\bfastlane\b\W{0,4}ready\b/);
  });

  it("test_row_shows_criteria_line_and_failed_count_only_when_carried", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    const view = await screenWith((by) => {
      by(BUILDING).progress = { done: 2, total: 7, unit: "steps" };
      // BO-4600f-1-i; the producer does not give this field yet
      by(BUILDING).headline_subgraph = { step_id: "build_acs", label: "Build ACs", level_id: "l1", done: 39, total: 70, unit: "ACs" };
      by(HOSTED).headline_subgraph = null;
      by(HUB).failed_leaf_count = 2;
    });
    expect(view.text(BUILDING)).toMatch(/\bBuild ACs\b\W{0,4}39\s*(of|\/)\s*70\s*ACs\b/);
    expect(view.text(BUILDING)).toMatch(/\b2\s*(of|\/)\s*7\s*steps\b/);
    expect(view.text(HUB)).toMatch(/\b2 (failed steps|steps failed)\b/i);
    expect(view.bare(RESTARTABLE)).toMatch(/\b1 (failed step|step failed)\b/i);
    for (const id of [HOSTED, OLD, BROKEN]) {
      expect(view.bare(id), id).not.toMatch(ANY_ACS);
      expect(view.bare(id), id).not.toMatch(ANY_FAILED_STEPS);
    }
  });

  it("test_restartable_comes_from_the_failure_and_stands_beside_the_state", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    let view = await screenWith();
    const yes = view.bare(RESTARTABLE);
    expect(hasToken(yes, "failed"), yes).toBe(true);
    expect(hasToken(yes, "restartable"), yes).toBe(true);
    const no = view.bare(NOT_RESTARTABLE);
    expect(hasToken(no, "failed"), no).toBe(true);
    expect(no).not.toMatch(/restartable/i);
    for (const id of [HUB, BUILDING, OLD]) expect(view.text(id), id).not.toMatch(/restartable/i);

    view = await screenWith((by) => {
      by(RESTARTABLE).failure = null;
    });
    const unrecorded = view.bare(RESTARTABLE);
    expect(hasToken(unrecorded, "failed"), unrecorded).toBe(true);
    expect(unrecorded, "the state alone never says restartable").not.toMatch(/restartable/i);
    expect(view.bare(BROKEN)).toMatch(/\bunreadable\b/i);
  });

  it("test_no_priority_reads_none_and_no_workspace_says_so", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    const view = await screenWith();
    expect(view.text(HOSTED)).toMatch(/\bpriority\b\W{0,4}none\b/i);
    expect(view.text(HOSTED)).toMatch(NO_WORKSPACE);
    expect(view.text(OLD)).toMatch(/\bpriority\b\W{0,4}unknown\b/i);
    expect(view.text(OLD)).not.toMatch(/\bpriority\b\W{0,4}none\b/i);
    expect(view.text(BUILDING), "control: a run with workspaces").not.toMatch(NO_WORKSPACE);
  });
});
