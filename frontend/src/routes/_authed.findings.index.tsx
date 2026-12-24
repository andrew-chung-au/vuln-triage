import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useRef, useState } from "react";
import noResultsArt from "../../design/Empty-State-No-Results.svg";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { FindingsTable } from "@/components/vt/FindingsTable";
import { Icon } from "@/components/vt/Icons";
import { StatTiles } from "@/components/vt/StatTiles";
import { Banner, EmptyState, ErrorPanel, LiveStatus, Skeleton } from "@/components/vt/States";
import { NO_FILTERS, filterFindings, hasStaleData, type FindingFilters } from "@/lib/findings";
import { services, STATUS_LABEL, type FindingStatus } from "@/services";

export const Route = createFileRoute("/_authed/findings/")({
  head: () => ({
    meta: [
      { title: "Findings — VulnTriage" },
      { name: "description", content: "Vulnerable dependencies ranked P1 to P4 by KEV, EPSS and asset context." },
      { property: "og:title", content: "Findings — VulnTriage" },
      { property: "og:description", content: "Ranked vulnerability findings across your assets." },
    ],
  }),
  component: Findings,
});

function Findings() {
  const { data, isError, error, refetch } = useQuery({ queryKey: ["findings"], queryFn: () => services.listFindings() });
  const [filters, setFilters] = useState(NO_FILTERS);
  const [group, setGroup] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);

  const visible = data && filterFindings(data, filters);
  const assetNames = Array.from(new Set(data?.map((f) => f.asset.name))).sort();
  const set = (change: Partial<FindingFilters>) => setFilters((f) => ({ ...f, ...change }));

  function resetFilters() {
    setFilters(NO_FILTERS);
    // The button that was pressed goes away, so give the focus a place to go.
    searchRef.current?.focus();
  }

  return (
    <div className="flex flex-col gap-4 lg:gap-6">
      <LiveStatus>
        {visible ? `Showing ${visible.length} of ${data.length} findings` : isError ? "" : "Loading findings…"}
      </LiveStatus>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h1 className="type-h1">Findings</h1>
        <p className="type-small text-muted-foreground">Ranked by priority tier, P1 highest.</p>
      </div>

      <StatTiles findings={data} />

      {isError && (
        <ErrorPanel title={data ? "The findings could not be refreshed" : "The findings could not be loaded"} error={error} onRetry={() => void refetch()} />
      )}
      {data?.some(hasStaleData) && (
        <Banner icon="clock" className="shadow-hard">Some findings are stale. Showing the last known data for them.</Banner>
      )}

      <section aria-label="Filter findings" className="grid grid-cols-2 items-center gap-3 lg:flex">
        <div className="relative col-span-2 lg:min-w-60 lg:flex-1">
          <Icon name="search" className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2" />
          <input
            ref={searchRef}
            type="search"
            aria-label="Search findings"
            placeholder="Filter by package, CVE ID, or asset..."
            className="type-mono-sm h-10 w-full min-w-0 rounded-md border-2 bg-card pr-3 pl-9 text-foreground"
            value={filters.search}
            onChange={(e) => set({ search: e.target.value })}
          />
        </div>
        <Select aria-label="Filter by asset" className="col-span-2 lg:w-auto lg:max-w-64" value={filters.asset} onChange={(e) => set({ asset: e.target.value })}>
          <option value="all">All assets</option>
          {assetNames.map((n) => <option key={n} value={n}>{n}</option>)}
        </Select>
        <Select aria-label="Filter by tier" className="lg:w-auto" value={filters.tier} onChange={(e) => set({ tier: e.target.value as FindingFilters["tier"] })}>
          <option value="all">All tiers</option>
          {(["P1", "P2", "P3", "P4"] as const).map((t) => <option key={t} value={t}>{t}</option>)}
        </Select>
        <Select aria-label="Filter by status" className="lg:w-auto" value={filters.status} onChange={(e) => set({ status: e.target.value as FindingFilters["status"] })}>
          <option value="all">All statuses</option>
          {(Object.keys(STATUS_LABEL) as FindingStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </Select>
        <label className="type-mono-sm col-span-2 flex w-fit cursor-pointer items-center gap-2">
          <input type="checkbox" className="size-4 cursor-pointer" checked={group} onChange={(e) => setGroup(e.target.checked)} /> Group by asset
        </label>
      </section>

      {!visible ? (
        !isError && <Skeleton />
      ) : data.length > 0 && visible.length === 0 ? (
        <EmptyState image={noResultsArt} title="No matching findings" text="Clear your active filters to view all findings.">
          <Button variant="outline" size="sm" onClick={resetFilters}>Reset filters</Button>
        </EmptyState>
      ) : (
        <FindingsTable findings={visible} groupByAsset={group} />
      )}
    </div>
  );
}
