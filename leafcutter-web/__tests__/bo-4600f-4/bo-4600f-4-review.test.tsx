/**
 * BO-4600f-4 - review findings: the priority reason, long texts, screen reader
 * text, hover titles, badge contrast, malformed figures and section names.
 *
 * covers: BO-4600f-4
 */
import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { rowOf } from "../bo-4600a-1/run-screen";
import { endInstall, newInstall, openRun, openRunScreen, pageText, textOf } from "../bo-4600g-3/support";
import config from "../../vitest.config";
import { BUILDING, HOSTED, OLD, entries, serveReal, status } from "./real-runs";

vi.mock("server-only", () => ({}));
vi.mock("next/headers", () => ({ headers: () => new Headers(), cookies: () => ({ get: () => undefined }) }));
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

const change = (id: string, over: Record<string, unknown>) =>
  entries().map((run) => (run.run_id === id ? { ...run, ...over } : run));
const row = async (id: string) => rowOf((await openRunScreen()).container, id);

// ---- contrast of the state badge ------------------------------------------

const CSS = fs.readFileSync(path.resolve(__dirname, "../../app/globals.css"), "utf8");
type Rgb = number[];

function rgb(h: number, s: number, l: number): Rgb {
  const a = (s / 100) * Math.min(l / 100, 1 - l / 100);
  return [0, 8, 4].map((n) => {
    const k = (n + h / 30) % 12;
    return 255 * (l / 100 - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)));
  });
}
const token = (name: string): Rgb => {
  const m = new RegExp(`--${name}:\\s*([\\d.]+) ([\\d.]+)% ([\\d.]+)%`).exec(CSS)!;
  return rgb(+m[1], +m[2], +m[3]);
};
const over = (top: Rgb, alpha: number, under: Rgb) => top.map((c, i) => c * alpha + under[i] * (1 - alpha));
const luminance = (c: Rgb) => {
  const [r, g, b] = c.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: Rgb, b: Rgb) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

describe("BO-4600f-4: review findings", () => {
  it("test_priority_reason_is_shown_beside_low_and_unknown", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    const partial = "3 of the run's 4 criteria were not found.";
    const unknown = entries().find((r) => r.run_id === OLD)!.priority_reason.text;
    const runs = change(BUILDING, { priority: "low", priority_reason: { code: "some_not_found", text: partial } });
    // The recorded status answers carry no priority; a status that does is shown too.
    const answer = { ...status(OLD), priority_status: "unknown", priority_reason: { code: "not_recorded", text: unknown } };
    serveReal(stub, runs, { [OLD]: answer });
    const { container } = await openRunScreen();
    expect(textOf(rowOf(container, BUILDING))).toContain(partial);
    expect(textOf(rowOf(container, OLD))).toContain(unknown);
    await openRun(OLD);
    expect(pageText()).toContain(unknown);
  });

  it("test_long_workspace_state_reason_may_break", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    const reason = "x".repeat(300);
    const workspaces = [{ kind: "ac", state: null, state_reason: reason }];
    serveReal(stub, change(BUILDING, { workspaces }), { [BUILDING]: { ...status(BUILDING), workspaces } });
    const breaks = () => {
      expect(screen.getByText(reason).classList).toContain("min-w-0");
      expect(screen.getByText(reason).classList).toContain("break-words");
    };
    await row(BUILDING);
    breaks();
    await openRun(BUILDING);
    breaks();
  });

  it("test_queue_place_has_text_for_screen_readers", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    const cell = (await row(BUILDING)).firstElementChild as HTMLElement;
    expect(cell.querySelector(".sr-only")?.textContent).toMatch(/place in the list/i);
  });

  it("test_no_hover_title_lies_under_the_row_link", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    const { container } = await openRunScreen();
    expect(container.querySelectorAll("li:has(a) [title]")).toHaveLength(0);
  });

  it("test_reason_of_a_row_without_a_link_is_not_cut", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    const text = "A long reason of a run that has no page of its own.";
    serveReal(stub, change(BUILDING, { run_id: "bad id", reason: { code: "unreadable", text } }));
    await openRunScreen();
    expect(screen.getByText(text).className).not.toContain("line-clamp");
  });

  it("test_waiting_host_badge_text_has_contrast_4_5", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    await row(HOSTED);
    const classes = screen.getByText("waiting_host").className;
    const custom = /text-\[hsl\(([\d.]+)_([\d.]+)%_([\d.]+)%\)\]/.exec(classes);
    const text = custom ? rgb(+custom[1], +custom[2], +custom[3]) : token("chart-4");
    // The row's own background at rest, under the pointer and while pressed.
    for (const alpha of [0, 0.5, 0.7]) {
      const behind = over(token("chart-4"), 0.1, over(token("secondary"), alpha, token("card")));
      expect(ratio(text, behind), `row fill ${alpha}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it.each([
    ["progress", { done: "5", total: 15, unit: "steps" }],
    ["progress", "5/15"],
    ["headline_subgraph", { done: 39, total: 70, unit: "ACs" }],
  ])("test_malformed_%s_reads_unavailable", async (field, value) => {
    // covers: BO-4600f-4
    // angle: failure
    serveReal(stub, change(HOSTED, { [field]: value }), { [HOSTED]: { ...status(HOSTED), [field]: value } });
    const word = field === "progress" ? "Progress unavailable" : "Criteria count unavailable";
    expect(textOf(await row(HOSTED))).toContain(word);
    await openRun(HOSTED);
    expect(pageText()).toContain(word);
  });

  it("test_absent_figures_do_not_read_unavailable", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    serveReal(stub);
    expect(textOf(await row(OLD))).not.toMatch(/(progress|count) unavailable/i);
  });

  it("test_section_of_unfinished_runs_has_a_name", async () => {
    // covers: BO-4600f-4
    // angle: criterion
    serveReal(stub);
    await openRunScreen();
    expect(screen.getByRole("region", { name: /^unfinished runs$/i })).toBeTruthy();
  });

  it("test_hooks_get_more_than_the_default_10_seconds", () => {
    // covers: BO-4600f-4
    // angle: failure
    expect((config as { test?: { hookTimeout?: number } }).test?.hookTimeout ?? 10000).toBeGreaterThan(10000);
  });
});

describe("BO-4600f-4: section names", () => {
  const unfinished = () => screen.queryAllByRole("region", { name: /unfinished/i });

  it("test_runs_without_a_list_section_are_not_named_unfinished", async () => {
    // covers: BO-4600f-4
    // angle: failure
    serveReal(stub, entries().map((run) => ({ ...run, list_section: undefined })));
    const { container } = await openRunScreen();
    expect(rowOf(container, BUILDING), "control: the rows are there").toBeTruthy();
    expect(unfinished()).toHaveLength(0);
  });

  it("test_only_the_section_of_queued_runs_is_named_unfinished", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    serveReal(stub);
    await openRunScreen();
    expect(unfinished()).toHaveLength(1);
    expect(textOf(unfinished()[0])).toContain(BUILDING);
  });

  it("test_a_section_with_one_run_of_unknown_section_is_not_named", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    serveReal(stub, change(BUILDING, { list_section: undefined }));
    await openRunScreen();
    expect(unfinished()).toHaveLength(0);
  });
});

describe("BO-4600f-4: priority reason on the run page", () => {
  it("test_a_run_without_a_priority_reason_gets_no_empty_wrapper", async () => {
    // covers: BO-4600f-4
    // angle: boundary
    serveReal(stub);
    await openRun(HOSTED);
    const header = document.querySelector("header")!;
    // The progress bar has empty boxes of its own; only the spaced wrapper counts.
    expect(header.querySelectorAll("div.mb-2:empty")).toHaveLength(0);
  });
});
