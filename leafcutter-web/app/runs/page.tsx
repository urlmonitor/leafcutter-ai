import * as React from "react";
import { getRuns } from "@/lib/data/runs";
import { PageHeader } from "@/components/ui/kit";
import { FreshRead } from "@/components/runs/fresh-read";
import { RunList } from "@/components/runs/run-list";
import { RunListUnavailable } from "@/components/runs/run-list-unavailable";

// Read the run command on every request; a stored list would pass as current.
export const dynamic = "force-dynamic";

export default async function RunsPage() {
  const list = await getRuns();
  return (
    <div className="animate-fade-in">
      <PageHeader
        eyebrow="Runs"
        title="What each run is doing, and who it waits for"
        description="Every run of this project as the run command lists it, read again on each visit."
      />
      <div className="mb-5 rounded-lg border border-info/30 bg-info/10 px-4 py-3">
        <p className="eyebrow mb-1">Runs, not the plan board</p>
        <p className="text-sm text-foreground">This page lists runs. It is not the plan board.</p>
      </div>
      <FreshRead readId={crypto.randomUUID()}>
        {list.ok ? <RunList runs={list.runs} /> : <RunListUnavailable cause={list.cause} />}
      </FreshRead>
    </div>
  );
}
