import { isOwnerless, type FindingStatus, type FindingWithAsset, type Tier } from "@/services/types";

export interface FindingFilters {
  search: string;
  asset: string;
  tier: "all" | Tier;
  status: "all" | FindingStatus;
}

export const NO_FILTERS: FindingFilters = { search: "", asset: "all", tier: "all", status: "all" };

/** Plain, case-insensitive substring match; the search text is never read as a pattern. */
function matchesSearch(f: FindingWithAsset, search: string): boolean {
  const wanted = search.trim().toLowerCase();
  if (wanted === "") return true;
  return [f.package, f.asset.name, f.vulnerabilityId, f.cveId, ...(f.aliases ?? [])].some(
    (value) => value?.toLowerCase().includes(wanted) ?? false,
  );
}

/** Keeps the findings that match every filter, in the order given. Never re-sorts. */
export function filterFindings(findings: FindingWithAsset[], filters: FindingFilters): FindingWithAsset[] {
  return findings.filter(
    (f) =>
      (filters.asset === "all" || f.asset.name === filters.asset) &&
      (filters.tier === "all" || f.tier === filters.tier) &&
      (filters.status === "all" || f.status === filters.status) &&
      matchesSearch(f, filters.search),
  );
}

export interface FindingCounts {
  openP1: number;
  openP2: number;
  awaitingOwner: number;
  fixed: number;
}

/** The four summary tiles. "Open" is the status `open` only. */
export function countFindings(findings: FindingWithAsset[]): FindingCounts {
  const open = findings.filter((f) => f.status === "open");
  return {
    openP1: open.filter((f) => f.tier === "P1").length,
    openP2: open.filter((f) => f.tier === "P2").length,
    awaitingOwner: open.filter((f) => isOwnerless(f.asset)).length,
    fixed: findings.filter((f) => f.status === "fixed").length,
  };
}

export const hasStaleData = (f: FindingWithAsset) => f.stale || f.kevStale || f.epssStale;
