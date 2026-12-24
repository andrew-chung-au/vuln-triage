import { countFindings } from "@/lib/findings";
import type { FindingWithAsset } from "@/services/types";

function Tile({ label, value, marker }: { label: string; value: number | undefined; marker?: React.ReactNode }) {
  return (
    <div className="flex flex-col justify-between gap-1 rounded-md border-2 bg-card p-3 shadow-hard lg:gap-2 lg:p-4">
      <dt className="type-mono-sm flex min-h-[22px] items-center justify-between gap-2 uppercase text-muted-foreground">
        {label}
        {marker}
      </dt>
      <dd className="type-display tabular-nums">
        {value ?? <><span aria-hidden="true">–</span><span className="sr-only">not available</span></>}
      </dd>
    </div>
  );
}

const tierMarker = "rounded-sm border border-ink px-1.5 py-0.5";

/** Counts over every loaded finding, whatever filters are set. No number shows until there is data. */
export function StatTiles({ findings }: { findings: FindingWithAsset[] | undefined }) {
  const counts = findings && countFindings(findings);
  return (
    <section aria-label="Summary">
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-4">
        <Tile label="Open P1" value={counts?.openP1} marker={<span aria-hidden="true" className={`${tierMarker} bg-tier-p1 text-tier-p1-foreground`}>P1</span>} />
        <Tile label="Open P2" value={counts?.openP2} marker={<span aria-hidden="true" className={`${tierMarker} bg-tier-p2 text-tier-p2-foreground`}>P2</span>} />
        <Tile label="Awaiting owner" value={counts?.awaitingOwner} />
        <Tile label="Fixed" value={counts?.fixed} marker={<span aria-hidden="true" className="size-3 rounded-sm border border-ink bg-fixed" />} />
      </dl>
    </section>
  );
}
