/**
 * BO-4600a-1 - an answer the run screens have shown once is never shown again
 * as current. Next's router keeps rendered pages and puts them back on a link
 * or on the browser's Back button; a test cannot drive that router, so the same
 * server answer is mounted a second time here, which is what putting it back is.
 * covers: BO-4600a-1
 */
import * as React from "react";
import path from "node:path";
import { render, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StubInstall } from "../helpers/stub-run-command";
import { FOUR_IDS, WAITING_ID, dropStub, serveFour, textOf, useStub } from "./run-screen";
import nextConfig from "../../next.config.mjs";

const nav = vi.hoisted(() => ({ refresh: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: vi.fn(),
  redirect: vi.fn(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: nav.refresh }),
  usePathname: () => "/runs",
  useSearchParams: () => new URLSearchParams(),
}));

let stub: StubInstall;
beforeEach(() => {
  vi.clearAllMocks();
  stub = useStub();
  serveFour(stub);
});
afterEach(() => dropStub(stub));

const SCREENS: Array<[string, string, unknown]> = [
  ["the run list", "../../app/runs/page.tsx", { params: {} }],
  ["a run page", "../../app/runs/[...path]/page.tsx", { params: { path: [WAITING_ID] } }],
];

describe("run screens put back by the router", () => {
  it.each(SCREENS)("test_%s_shown_again_is_read_anew_instead", async (_label, file, props) => {
    // covers: BO-4600a-1
    // angle: failure
    const Page = (await import(/* @vite-ignore */ path.resolve(__dirname, file))).default;
    const answer = (await Page(props)) as React.ReactElement;

    const first = render(<React.StrictMode>{answer}</React.StrictMode>);
    expect(textOf(first.container)).toContain(WAITING_ID);
    expect(nav.refresh, "a new answer is shown as it is").not.toHaveBeenCalled();
    cleanup();

    const again = render(answer);
    expect(nav.refresh).toHaveBeenCalledTimes(1);
    for (const id of FOUR_IDS) expect(textOf(again.container)).not.toContain(id);
    expect(textOf(again.container)).toMatch(/reading/i);

    again.rerender((await Page(props)) as React.ReactElement);
    expect(textOf(again.container), "the new answer is shown").toContain(WAITING_ID);
    expect(nav.refresh).toHaveBeenCalledTimes(1);
  });

  it("test_a_link_does_not_reuse_a_page_the_router_still_holds", () => {
    // covers: BO-4600a-1
    // angle: failure
    // Next 14 otherwise reuses a dynamic page for 30 s, anew on each reuse.
    expect((nextConfig as any).experimental?.staleTimes?.dynamic).toBe(0);
  });
});
