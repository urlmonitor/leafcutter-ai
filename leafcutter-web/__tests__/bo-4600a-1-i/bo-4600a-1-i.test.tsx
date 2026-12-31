/**
 * BO-4600a-1-i - a run whose record cannot be read appears on the screen by
 * name as unreadable, and the other runs are still shown.
 * covers: BO-4600a-1-i
 *
 * The unreadable entry is {run_id, name: run_id, status: null,
 * markers: ["unreadable"], reason: {code, text}} (BO-4600f-1-iii, DK-900e-2-ii).
 */
import fs from "node:fs";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import {
  FOUR_IDS,
  FOUR_RUNS,
  WAITING_ID,
  dropStub,
  expectNoShell,
  hasToken,
  isReadCall,
  loadRunsModule,
  renderRunsPage,
  rowOf,
  runLinks,
  serve,
  textOf,
  useStub,
  type Spawned,
} from "../bo-4600a-1/run-screen";

const probe = vi.hoisted(() => ({ spawned: [] as Spawned[], touched: [] as string[] }));

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("node:child_process", async (importOriginal) => {
  const { spyChildProcess } = await import("../bo-4600a-1/run-screen");
  return spyChildProcess(await importOriginal(), probe.spawned);
});
// Record every path opened, so that reading the broken run's files would show.
vi.mock("node:fs", async (importOriginal) => {
  const actual = await importOriginal<any>();
  const wrapped: any = { ...actual, promises: { ...actual.promises } };
  const record = (target: any, source: any, name: string) => {
    target[name] = (...args: unknown[]) => {
      probe.touched.push(String(args[0]));
      return source[name](...args);
    };
  };
  for (const n of ["readFileSync", "readdirSync", "openSync", "statSync", "readFile", "open", "createReadStream"]) {
    record(wrapped, actual, n);
  }
  for (const n of ["readFile", "readdir", "open", "stat"]) record(wrapped.promises, actual.promises, n);
  wrapped.default = wrapped;
  return wrapped;
});
vi.mock("node:fs/promises", async (importOriginal) => {
  const actual = await importOriginal<any>();
  const wrapped: any = { ...actual };
  for (const n of ["readFile", "readdir", "open", "stat"]) {
    wrapped[n] = (...args: unknown[]) => {
      probe.touched.push(String(args[0]));
      return actual[n](...args);
    };
  }
  wrapped.default = wrapped;
  return wrapped;
});

const BROKEN = "pf-20261025-x0c9";
const REASON = "Run record ends half-way through (run.json, line 1, column 212).";
const BROKEN_ENTRY = {
  run_id: BROKEN,
  name: BROKEN,
  status: null,
  markers: ["unreadable"],
  reason: { code: "unreadable", text: REASON },
};
/** The broken entry sits in the middle of the list. */
const FIVE = [FOUR_RUNS[0], FOUR_RUNS[1], BROKEN_ENTRY, FOUR_RUNS[2], FOUR_RUNS[3]] as any[];

let stub: StubInstall;
beforeEach(() => {
  probe.spawned.length = 0;
  probe.touched.length = 0;
  stub = useStub();
});
afterEach(() => dropStub(stub));

function expectBrokenRow(container: HTMLElement) {
  const text = textOf(rowOf(container, BROKEN));
  expect(text).toContain(REASON);
  const rest = text.split(REASON).join(" ");
  expect(rest, "named apart from the reason").toContain(BROKEN);
  expect(rest, "marked unreadable").toMatch(/unreadable/i);
}

describe("run list screen with an unreadable run", () => {
  it("test_unreadable_run_is_shown_by_name_marked_unreadable_with_the_list_reason", async () => {
    // covers: BO-4600a-1-i
    // angle: criterion
    serve(stub, FIVE);
    // the recorder sees reads of a path that names the run
    expect(fs.readdirSync(stub.root).length).toBeGreaterThan(0);
    expect(probe.touched).toContain(stub.root);
    probe.touched.length = 0;

    const { container } = await renderRunsPage();
    expectBrokenRow(container);
    expect(probe.touched.filter((p) => p.includes(BROKEN))).toEqual([]);
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
  });

  it("test_other_four_runs_still_render_beside_an_unreadable_entry", async () => {
    // covers: BO-4600a-1-i
    // angle: criterion
    serve(stub, FIVE);
    const { container } = await renderRunsPage();
    expectBrokenRow(container);
    for (const run of FOUR_RUNS) {
      const row = rowOf(container, run.run_id);
      const text = textOf(row);
      expect(hasToken(text, run.route), text).toBe(true);
      expect(hasToken(text, run.status), text).toBe(true);
      expect(text).not.toMatch(/unreadable/i);
      expect(row.querySelector(`a[href="/runs/${run.run_id}"]`)).not.toBeNull();
    }
    expect(hasToken(textOf(rowOf(container, WAITING_ID)), "gate-ba")).toBe(true);
    expect(runLinks(container).filter((h) => FOUR_IDS.some((id) => h === `/runs/${id}`))).toHaveLength(4);
  });

  it("test_screen_never_reports_no_runs_when_an_entry_is_unreadable", async () => {
    // covers: BO-4600a-1-i
    // angle: discrimination
    serve(stub, [BROKEN_ENTRY]);
    let view = await renderRunsPage();
    expectBrokenRow(view.container);
    expect(textOf(view.container)).not.toMatch(/\bno runs\b/i);

    cleanup();
    serve(stub, FIVE);
    view = await renderRunsPage();
    expect(textOf(view.container)).not.toMatch(/\bno runs\b/i);

    // the no-runs state belongs to a list of zero entries, and to it alone
    cleanup();
    serve(stub, []);
    view = await renderRunsPage();
    expect(textOf(view.container)).toMatch(/\bno runs\b/i);
    expect(textOf(view.container)).not.toMatch(/unreadable|unavailable/i);
  });

  it("test_run_screen_data_layer_is_reachable_through_the_real_run_command_call", async () => {
    // covers: BO-4600a-1-i
    // angle: reachability
    serve(stub, FIVE);
    const { getRuns } = await loadRunsModule();
    expect(typeof getRuns, "lib/data/runs.ts exports getRuns()").toBe("function");
    const loaded = JSON.stringify(await getRuns());
    expect(loaded).toContain(BROKEN);
    expect(loaded).toContain(REASON);
    expect(stub.calls()).toContainEqual(["list"]);
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
    expectNoShell(probe.spawned);

    const { container } = await renderRunsPage();
    expectBrokenRow(container);
    expectNoShell(probe.spawned);
  });
});
