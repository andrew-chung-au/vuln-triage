import { Link } from "@tanstack/react-router";
import noFindingsArt from "../../../design/Empty-State-No-Findings.svg";
import { useCardLayout } from "@/hooks/use-card-layout";
import { cn } from "@/lib/utils";
import { isOwnerless, type FindingWithAsset } from "@/services/types";
import { EpssMeter, Flag, KevFlag, StatusBadge, TierBadge, formatVersions } from "./Badges";
import { Icon } from "./Icons";
import { EmptyState } from "./States";

function PackageLink({ f, className }: { f: FindingWithAsset; className?: string }) {
  return (
    <Link
      to="/findings/$findingId"
      params={{ findingId: f.id }}
      className={cn("type-mono rounded-sm underline decoration-1 underline-offset-4 hover:decoration-2", className)}
    >
      {f.package}
    </Link>
  );
}

function OwnerLine({ f }: { f: FindingWithAsset }) {
  if (isOwnerless(f.asset)) return <Flag tone="warning">ownerless</Flag>;
  return <span className="type-small text-muted-foreground">Owner: {f.asset.ownerName ?? f.asset.ownerEmail}</span>;
}

function Markers({ f }: { f: FindingWithAsset }) {
  return (
    <>
      {f.signalsChanged && <Flag tone="warning">signals changed</Flag>}
      {f.stale && <Flag tone="warning">stale</Flag>}
    </>
  );
}

function AssetContext({ f }: { f: FindingWithAsset }) {
  return (
    <div className="type-small flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-foreground">
      <span className="inline-flex items-center gap-1">
        <Icon name="shield" className="size-3.5" />
        <span>criticality: {f.asset.criticality}</span>
      </span>
      <span className="inline-flex items-center gap-1">
        <Icon name={f.asset.internetFacing ? "globe" : "server"} className="size-3.5" />
        <span>{f.asset.internetFacing ? "internet-facing" : "internal"}</span>
      </span>
    </div>
  );
}

const cell = "px-4 py-3 align-top";

function Row({ f }: { f: FindingWithAsset }) {
  const withdrawn = f.status === "withdrawn";
  return (
    <tr data-testid="finding-row" data-id={f.id} className={withdrawn ? "bg-muted" : undefined}>
      <td className={cell}><TierBadge tier={f.tier} /></td>
      <td className={cell}>
        <div className="flex flex-col gap-1">
          <span className="type-mono">{f.asset.name}</span>
          <OwnerLine f={f} />
        </div>
      </td>
      <td className={cell}>
        <div className="flex flex-col items-start gap-1">
          <PackageLink f={f} />
          <span className="type-mono-sm text-muted-foreground">
            {f.ecosystem} · {formatVersions(f.dependencies)} · {f.vulnerabilityId}
          </span>
        </div>
      </td>
      <td className={cell}>
        <StatusBadge status={f.status} />
        {withdrawn && <div className="type-small mt-1 text-muted-foreground">left its feed</div>}
      </td>
      <td className={cell}>
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <KevFlag kev={f.kev} stale={f.kevStale} />
            <EpssMeter epss={f.epss} stale={f.epssStale} tier={f.tier} />
            <Markers f={f} />
          </div>
          <AssetContext f={f} />
        </div>
      </td>
    </tr>
  );
}

const th = "type-mono-sm whitespace-nowrap px-4 py-3 text-left";

function Table({ rows, label }: { rows: FindingWithAsset[]; label: string }) {
  return (
    <div className="rounded-md border-2 bg-card shadow-hard">
      <table aria-label={label} className="w-full border-collapse">
        <thead className="border-b-2 bg-muted">
          <tr>
            <th scope="col" className={th}>Tier</th>
            <th scope="col" className={th}>Asset</th>
            <th scope="col" className={th}>Package</th>
            <th scope="col" className={th}>Status</th>
            <th scope="col" className={cn(th, "w-2/5")}>Why it ranks here</th>
          </tr>
        </thead>
        <tbody className="divide-y-2 divide-border">
          {rows.map((f) => <Row key={f.id} f={f} />)}
        </tbody>
      </table>
    </div>
  );
}

/** The whole card opens the finding: the link's ::after covers it. */
function Card({ f }: { f: FindingWithAsset }) {
  const withdrawn = f.status === "withdrawn";
  return (
    <li
      data-testid="finding-row"
      data-id={f.id}
      className={cn("relative flex flex-col gap-2 rounded-md border-2 p-4 shadow-hard", withdrawn ? "bg-muted" : "bg-card")}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <TierBadge tier={f.tier} size="sm" />
          <KevFlag kev={f.kev} stale={f.kevStale} />
          <Markers f={f} />
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <StatusBadge status={f.status} />
          {withdrawn && <span className="type-small text-muted-foreground">left its feed</span>}
        </div>
      </div>
      <div className="flex flex-col gap-1">
        <p className="type-mono">
          <PackageLink f={f} className="after:absolute after:inset-0" /> on {f.asset.name}
        </p>
        <p className="type-mono-sm text-muted-foreground">
          {f.ecosystem} · installed {formatVersions(f.dependencies)} · {f.vulnerabilityId}
        </p>
        <OwnerLine f={f} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t pt-2">
        <EpssMeter epss={f.epss} stale={f.epssStale} tier={f.tier} />
        <AssetContext f={f} />
      </div>
    </li>
  );
}

function Findings({ rows, label }: { rows: FindingWithAsset[]; label: string }) {
  const cards = useCardLayout();
  if (!cards) return <Table rows={rows} label={label} />;
  return (
    <ul role="list" aria-label={label} className="flex flex-col gap-3">
      {rows.map((f) => <Card key={f.id} f={f} />)}
    </ul>
  );
}

/** Renders findings exactly in the order given. Never re-sorts. */
export function FindingsTable({ findings, groupByAsset = false }: { findings: FindingWithAsset[]; groupByAsset?: boolean }) {
  if (findings.length === 0) {
    return (
      <EmptyState
        image={noFindingsArt}
        title="No findings"
        text="A finding appears here when a scan matches a dependency to a known vulnerability."
      />
    );
  }
  if (!groupByAsset) return <Findings rows={findings} label="Findings" />;

  const groups: { name: string; rows: FindingWithAsset[] }[] = [];
  for (const f of findings) {
    let g = groups.find((x) => x.name === f.asset.name);
    if (!g) groups.push((g = { name: f.asset.name, rows: [] }));
    g.rows.push(f);
  }
  return (
    <div className="space-y-6">
      {groups.map((g) => (
        <section key={g.name}>
          <h2 className="type-h2 mb-2">{g.name} <span className="text-muted-foreground">({g.rows.length})</span></h2>
          <Findings rows={g.rows} label={`Findings for ${g.name}`} />
        </section>
      ))}
    </div>
  );
}
