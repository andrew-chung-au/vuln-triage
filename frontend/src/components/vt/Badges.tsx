import { cn } from "@/lib/utils";
import { STATUS_LABEL, type Dependency, type FindingStatus, type KevValue, type Tier } from "@/services";

const tierClass: Record<Tier, string> = {
  P1: "bg-tier-p1 text-tier-p1-foreground",
  P2: "bg-tier-p2 text-tier-p2-foreground",
  P3: "text-foreground",
  P4: "border-tier-p4 text-tier-p4",
};

const tierSize = {
  sm: "type-mono-sm size-8",
  md: "type-mono size-9",
  lg: "type-h2 size-10",
};

export function TierBadge({ tier, size = "md" }: { tier: Tier; size?: keyof typeof tierSize }) {
  return (
    <span data-testid="tier" className={cn("inline-flex shrink-0 items-center justify-center rounded-sm border-2", tierSize[size], tierClass[tier])}>
      {tier}
    </span>
  );
}

const pill = "type-mono-sm inline-flex w-fit items-center whitespace-nowrap rounded-sm px-2 py-0.5";

const statusClass: Record<FindingStatus, string> = {
  open: "",
  "risk accepted": "border-ink bg-accepted text-accepted-foreground",
  fixed: "border-ink bg-fixed text-fixed-foreground",
  withdrawn: "border-dashed border-tier-p4 text-tier-p4 line-through",
};

export function StatusBadge({ status }: { status: FindingStatus }) {
  return <span className={cn(pill, "border-2", statusClass[status])}>{STATUS_LABEL[status]}</span>;
}

const flagTones = {
  default: "border-2",
  danger: "border-2 border-tier-p1 bg-tier-p1 text-tier-p1-foreground",
  success: "border-2 border-ink bg-fixed text-fixed-foreground",
  caution: "border-2 border-ink bg-accepted text-accepted-foreground",
  warning: "border border-ink bg-warning text-warning-foreground",
  notice: "border-2 border-ink bg-notice text-notice-foreground",
  muted: "border border-border-muted text-muted-foreground",
  quiet: "border-2 border-dashed border-tier-p4 text-tier-p4",
};

export type FlagTone = keyof typeof flagTones;

export function Flag({ children, tone = "default" }: { children: React.ReactNode; tone?: FlagTone }) {
  return <span className={cn(pill, flagTones[tone])}>{children}</span>;
}

/** KEV renders straight from the contract's KevValue; only "KEV: listed" is a danger. */
export function KevFlag({ kev, stale }: { kev: KevValue; stale?: boolean }) {
  return (
    <Flag tone={kev === "KEV: listed" ? "danger" : "muted"}>
      {kev}{stale ? " (stale)" : ""}
    </Flag>
  );
}

const meterFill: Record<Tier, string> = {
  P1: "bg-tier-p1",
  P2: "bg-tier-p2",
  P3: "bg-foreground",
  P4: "bg-tier-p4",
};

/** The EPSS score as text, with a decorative bar when there is a score. */
export function EpssMeter({ epss, stale, tier }: { epss: number | null; stale?: boolean; tier: Tier }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {epss !== null && (
        <span aria-hidden="true" className="h-2 w-16 shrink-0 overflow-hidden rounded-sm border bg-muted">
          <span className={cn("block h-full", meterFill[tier])} style={{ width: `${epss * 100}%` }} />
        </span>
      )}
      <span className="type-mono-sm tabular-nums">{formatEpss(epss)}{stale ? " (stale)" : ""}</span>
    </span>
  );
}

/** The installed versions of a finding's dependency entries; null means "version unknown". */
export const formatVersions = (dependencies: Dependency[]) =>
  dependencies.length === 0 ? "version unknown" : dependencies.map((d) => d.version ?? "version unknown").join(", ");

export const formatEpss = (epss: number | null) => (epss === null ? "EPSS: n/a" : `EPSS: ${epss.toFixed(2)}`);
export const formatDate = (iso: string) => new Date(iso).toISOString().replace("T", " ").slice(0, 16) + " UTC";
