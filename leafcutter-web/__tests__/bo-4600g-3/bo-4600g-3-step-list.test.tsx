/**
 * BO-4600g-3 over the run command's status shape: the steps a person follows
 * are `step_list`; `steps` holds the raw step records.
 *
 * covers: BO-4600g-3
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import type { StubInstall } from "../helpers/stub-run-command";
import { endInstall, newInstall, openRun, pageText, textOf, type Json } from "./support";
import { FINALIZE, HUB, OLD, serveReal, status } from "../bo-4600f-4/real-runs";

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

const ACTOR: Record<string, RegExp> = { human: /\bperson\b/, llm: /\bmodel\b/, jev: /\bJev\b/, deterministic: /\bcode\b/ };

const stepItems = () => within(screen.getByRole("list", { name: /^steps$/i })).getAllByRole("listitem");

function expectStepList(run: Json) {
  const items = stepItems();
  expect(items, "one item per step, none dropped").toHaveLength(run.step_list.length);
  run.step_list.forEach((step: Json, n: number) => {
    const text = textOf(items[n]);
    expect(text, `step ${n}`).toContain(step.label);
    const rest = text.replace(step.label, " ");
    expect(rest, `${step.id} actor`).toMatch(ACTOR[step.actor_kind]);
    expect(rest, `${step.id} status`).toMatch(new RegExp(`\\b${step.status}\\b`));
  });
}

const currentLabels = (run: Json) =>
  stepItems().flatMap((item, n) => (item.getAttribute("aria-current") === "step" ? [run.step_list[n].label] : []));

describe("BO-4600g-3: the run page over the step list of the status", () => {
  it("test_run_page_shows_the_step_list_in_order_not_the_raw_step_records", async () => {
    // covers: BO-4600g-3
    // angle: seam
    const run = status(FINALIZE);
    expect(run.step_list).toHaveLength(8);
    expect(run.steps.length, "the raw records are another list").toBe(1);
    serveReal(stub);
    await openRun(FINALIZE);
    expectStepList(run);
    expect(pageText()).not.toContain("assemble_context");
    expect(currentLabels(run), "an ended run is at no step").toEqual([]);
  });

  it("test_run_page_marks_the_current_step_of_the_step_list", async () => {
    // covers: BO-4600g-3
    // angle: criterion
    const run = status(HUB);
    serveReal(stub);
    await openRun(HUB);
    expectStepList(run);
    expect(currentLabels(run)).toEqual(["Review the mock data"]);
  });

  it("test_run_without_a_step_list_says_so_and_shows_no_raw_records", async () => {
    // covers: BO-4600g-3
    // angle: boundary
    const run = status(OLD);
    expect(run.step_list).toBeNull();
    run.steps = [{ node_id: "triage", node_kind: "model", attempt: "attempt-1", outcome: "passed" }];
    serveReal(stub, undefined, { [OLD]: run });
    await openRun(OLD);
    expect(pageText()).toContain(OLD);
    expect(pageText()).toMatch(/step list[^.]*(unavailable|not recorded)/i);
    expect(screen.queryByRole("list", { name: /^steps$/i })).toBeNull();
    expect(pageText()).not.toMatch(/\btriage\b|attempt-1/);
  });
});
