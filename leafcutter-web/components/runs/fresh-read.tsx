"use client";

/**
 * Keeps an old answer of the run command from passing as current (BO-4600a-1).
 * The browser's Back and Forward buttons put back the page the router kept,
 * whatever `staleTimes` says. Each server render carries its own `readId`; one
 * that was shown before is hidden and read anew.
 */
import * as React from "react";
import { useRouter } from "next/navigation";

const shown = new Set<string>();

export function FreshRead({ readId, children }: { readId: string; children: React.ReactNode }) {
  const router = useRouter();
  const [oldId, setOldId] = React.useState<string | null>(null);
  // Survives the effect being run twice for one mount (strict mode).
  const counted = React.useRef<string | null>(null);

  // Before paint, so the old answer is never on screen.
  React.useLayoutEffect(() => {
    if (counted.current === readId) return;
    counted.current = readId;
    if (!shown.has(readId)) {
      shown.add(readId);
      return;
    }
    setOldId(readId);
    router.refresh();
  }, [readId, router]);

  if (oldId !== readId) return <>{children}</>;
  return (
    <p role="status" className="px-1 py-14 text-center text-sm text-muted-foreground">
      Reading the runs again…
    </p>
  );
}
