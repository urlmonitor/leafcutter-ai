/** The run list: one row per run, in the order the run command gives (BO-4600a-1). */
import * as React from "react";
import { Inbox } from "lucide-react";
import { EmptyState } from "@/components/ui/kit";
import { RunRow } from "@/components/runs/run-row";
import type { Run } from "@/lib/data/runs";

export function RunList({ runs }: { runs: Run[] }) {
  if (runs.length === 0) {
    return (
      <EmptyState
        title="No runs yet"
        hint="The run command answered, and its list is empty."
        icon={<Inbox className="h-6 w-6" />}
      />
    );
  }
  return (
    <ul className="panel overflow-hidden">
      {runs.map((run, index) => (
        <RunRow key={`${run.runId}-${index}`} run={run} />
      ))}
    </ul>
  );
}
