import * as React from "react";
import { notFound } from "next/navigation";
import { getRun, type RunLookup } from "@/lib/data/runs";
import { isSafeRunId } from "@/lib/run-control/run-command";
import { BackToRuns, RunDetail } from "@/components/runs/run-detail";
import { RunListUnavailable } from "@/components/runs/run-list-unavailable";
import { FreshRead } from "@/components/runs/fresh-read";
import { EmptyState } from "@/components/ui/kit";

// Read the run command on every request; a stored answer would pass as current.
export const dynamic = "force-dynamic";

export default async function RunPage({ params }: { params: { path: string[] } }) {
  const [runId, ...levels] = params.path;
  // Refused before any call. Addresses of a level inside a run have no page yet.
  if (!isSafeRunId(runId) || levels.length > 0) notFound();

  const found = await getRun(runId);
  return (
    <FreshRead readId={crypto.randomUUID()}>
      <Lookup runId={runId} found={found} />
    </FreshRead>
  );
}

function Lookup({ runId, found }: { runId: string; found: RunLookup }) {
  if (found.state === "found") return <RunDetail run={found.run} />;
  return (
    <div className="animate-fade-in">
      <BackToRuns />
      {found.state === "not-found" ? (
        <EmptyState
          title={`No run ${runId} in this project`}
          hint="The run list was read and does not hold this id."
        />
      ) : found.state === "list-unavailable" ? (
        <RunListUnavailable
          title="The run list is unavailable"
          explanation="Whether this run exists could not be checked."
          cause={found.cause}
        />
      ) : (
        <RunListUnavailable
          title="This run is unavailable"
          explanation="The run is in the run list, but its status could not be read."
          cause={found.cause}
        />
      )}
    </div>
  );
}
