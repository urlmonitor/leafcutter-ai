/** What a decision run recorded so far, in the order its status gives (BO-4600g-3-iii). */
import * as React from "react";
import { Panel } from "@/components/ui/kit";
import { Timestamp } from "@/components/runs/run-row";
import type { HistoryEntry } from "@/lib/data/runs";

export function RunHistory({ history }: { history: HistoryEntry[] | null }) {
  return (
    <Panel>
      <h2 className="eyebrow mb-3">History</h2>
      {history ? (
        <ol aria-label="History" className="ml-1 border-l border-border">
          {history.map((entry, index) => (
            <li key={index} className="relative flex flex-wrap justify-between gap-x-4 py-2 pl-5 text-sm">
              <span aria-hidden className="absolute -left-[5px] top-3.5 h-2 w-2 rounded-full bg-primary" />
              <span className="min-w-0 break-words text-foreground">{entry.text}</span>
              <span className="text-xs text-muted-foreground">
                {entry.at ? <Timestamp at={entry.at} /> : "time not given"}
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-destructive">The recorded entries of this run are unavailable.</p>
      )}
    </Panel>
  );
}
