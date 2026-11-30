import { cn } from "@/lib/utils";
import { STATUS_LABEL, type Dependency, type FindingStatus, type KevValue, type Tier } from "@/services";

const tierClass: Record<Tier, string> = {
  P1: "bg-tier-p1 text-tier-foreground",
  P2: "bg-tier-p2 text-black",
  P3: "bg-tier-p3 text-black",
  P4: "bg-tier-p4 text-tier-foreground",
};

export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <span data-testid="tier" className={cn("inline-flex min-w-9 justify-center rounded-sm border-2 border-border px-1.5 py-0.5 font-mono text-xs font-extrabold", tierClass[tier])}>
      {tier}
    </span>
  );
}

const statusClass: Record<FindingStatus, string> = {
  open: "border-border bg-card",
  "risk accepted": "border-border bg-warning text-black",
  fixed: "border-border bg-success text-black",
  withdrawn: "border-dashed border-muted-foreground text-muted-foreground line-through",
};

export function StatusBadge({ status }: { status: FindingStatus }) {
  return (
    <span className={cn("inline-flex rounded-sm border-2 px-1.5 py-0.5 font-mono text-xs font-semibold", statusClass[status])}>
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Flag({ children, tone = "default" }: { children: React.ReactNode; tone?: "default" | "danger" | "warning" | "muted" }) {
  const tones = {
    default: "bg-secondary text-secondary-foreground",
    danger: "bg-destructive text-destructive-foreground",
    warning: "bg-warning-soft text-warning-soft-foreground ring-1 ring-warning",
    muted: "bg-muted text-muted-foreground",
  };
  return <span className={cn("inline-flex rounded-sm px-1.5 py-0.5 font-mono text-xs font-medium", tones[tone])}>{children}</span>;
}

/** KEV renders straight from the contract's KevValue; only "KEV: listed" is a danger. */
export function KevFlag({ kev, stale }: { kev: KevValue; stale?: boolean }) {
  return (
    <Flag tone={kev === "KEV: listed" ? "danger" : "muted"}>
      {kev}{stale ? " (stale)" : ""}
    </Flag>
  );
}

/** The installed versions of a finding's dependency entries; null means "version unknown". */
export const formatVersions = (dependencies: Dependency[]) =>
  dependencies.length === 0 ? "version unknown" : dependencies.map((d) => d.version ?? "version unknown").join(", ");

export const formatEpss =(epss: number | null) => (epss === null ? "EPSS: n/a" : `EPSS: ${epss.toFixed(2)}`);
export const formatDate = (iso: string) => new Date(iso).toISOString().replace("T", " ").slice(0, 16) + " UTC";
