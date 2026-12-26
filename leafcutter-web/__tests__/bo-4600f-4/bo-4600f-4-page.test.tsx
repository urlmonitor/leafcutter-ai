/**
 * BO-4600f-4 - the run screen as a whole: no control over priority or order,
 * the real page over the run command's answer, and the 30 second wait.
 *
 * covers: BO-4600f-4
 */
import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { isReadCall, rowOf, runLinks } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRunScreen, textOf, type Json } from "../bo-4600g-3/support";
import { BUILDING, DELIVERED, RESTARTABLE, entries, serveReal } from "./real-runs";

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
afterEach(() => {
  vi.useRealTimers();
  endInstall(stub);
});

describe("BO-4600f-4: the run screen as a whole", () => {
  it("test_run_screen_offers_no_control_over_priority_or_order", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    const { container } = await openRunScreen();
    expect(runLinks(container), "control: the rows are there").toHaveLength(DELIVERED.length);
    for (const role of ["button", "combobox", "listbox", "textbox", "checkbox", "radio", "slider", "spinbutton", "menu"]) {
      expect(screen.queryAllByRole(role), role).toHaveLength(0);
    }
    expect(container.querySelectorAll('input, select, textarea, [draggable="true"], [aria-sort]')).toHaveLength(0);
    for (const header of screen.queryAllByRole("columnheader")) {
      expect(header.querySelector("a, button"), "no clickable column header").toBeNull();
    }
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
  });

  it("test_runs_page_renders_the_run_command_answer", async () => {
    // covers: BO-4600f-4
    // angle: reachability
    const recorded = entries();
    const base = recorded.find((r) => r.run_id === BUILDING)!;
    const filler: Json[] = Array.from({ length: 100 - recorded.length }, (_, n) => ({
      ...base,
      run_id: `gr-build-9${String(n).padStart(3, "0")}`,
      name: `Build: invented run ${n}`,
    }));
    const runs = [...recorded, ...filler];
    runs.find((r) => r.run_id === BUILDING)!.headline_subgraph = {
      step_id: "build_acs", label: "Build ACs", level_id: "l1", done: 39, total: 70, unit: "ACs",
    };
    serveReal(stub, runs);
    const { container } = await openRunScreen();

    expect(runLinks(container)).toEqual(runs.map((r) => `/runs/${r.run_id}`));
    expect(textOf(rowOf(container, RESTARTABLE))).toMatch(/\brestartable\b/);
    expect(textOf(rowOf(container, RESTARTABLE))).toMatch(/\b1 (failed step|step failed)\b/i);
    expect(textOf(rowOf(container, BUILDING))).toMatch(/\bBuild ACs\b\W{0,4}39\s*(of|\/)\s*70\s*ACs\b/);
    expect(stub.calls()).toContainEqual(["list"]);
    expect(stub.calls().filter((c) => !isReadCall(c))).toEqual([]);
  });

  it("test_list_that_does_not_answer_says_it_waited_30_seconds", async () => {
    // covers: BO-4600f-4
    // angle: failure
    fs.writeFileSync(path.join(stub.root, ".leafcutter", "bin", "stub.cjs"), "setTimeout(() => {}, 60000);\n");
    // Load page and loader first; only the wait itself runs on a faked clock.
    serveReal(stub);
    const Page = (await import("@/app/runs/page")).default;
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    const pending = Page();
    await vi.advanceTimersByTimeAsync(30_001);
    vi.useRealTimers();
    const { container } = render(await pending);
    expect(textOf(container)).toContain("did not answer within 30 seconds");
    expect(textOf(container)).toContain("Run list unavailable");
    expect(textOf(container)).not.toMatch(/\bno runs\b/i);
  });
});
