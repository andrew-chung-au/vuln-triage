import { Link } from "@tanstack/react-router";
import { EmptyState } from "./EmptyState";
import type { FindingWithAsset } from "@/services/types";
import { Flag, KevFlag, StatusBadge, TierBadge, formatEpss, formatVersions } from "./Badges";

function Row({ f }: { f: FindingWithAsset }) {
  const withdrawn = f.status === "withdrawn";
  return (
    <tr data-testid="finding-row" data-id={f.id} className={withdrawn ? "bg-muted/60 text-muted-foreground" : "hover:bg-muted/60"}>
      <td className="px-4 py-3 align-top"><TierBadge tier={f.tier} /></td>
      <td className="px-4 py-3 align-top">{f.asset.name}</td>
      <td className="px-4 py-3 align-top">
        <Link to="/findings/$findingId" params={{ findingId: f.id }} className="font-mono font-semibold underline decoration-2 underline-offset-2 hover:bg-primary hover:text-primary-foreground">
          {f.package}
        </Link>
        <div className="font-mono text-xs text-muted-foreground">{f.ecosystem} · {formatVersions(f.dependencies)}</div>
        <div className="font-mono text-xs text-muted-foreground">{f.vulnerabilityId}</div>
      </td>
      <td className="px-4 py-3 align-top">
        <StatusBadge status={f.status} />
        {withdrawn && <div className="mt-1 text-xs">left its feed</div>}
      </td>
      <td className="px-4 py-3 align-top">
        <div className="flex flex-wrap gap-1">
          <KevFlag kev={f.kev} stale={f.kevStale} />
          <Flag>{formatEpss(f.epss)}{f.epssStale ? " (stale)" : ""}</Flag>
          {f.signalsChanged && <Flag tone="warning">signals changed</Flag>}
          {f.stale && <Flag tone="warning">stale</Flag>}
          <Flag>criticality: {f.asset.criticality}</Flag>
          <Flag tone={f.asset.internetFacing ? "warning" : "muted"}>
            {f.asset.internetFacing ? "internet-facing" : "internal"}
          </Flag>
        </div>
      </td>
    </tr>
  );
}

function Table({ rows }: { rows: FindingWithAsset[] }) {
  return (
    <div className="overflow-x-auto rounded-md border-2 bg-card brutal-shadow">
      <table className="w-full text-sm">
        <thead className="border-b-2 bg-secondary text-left font-mono text-xs">
          <tr>
            <th className="px-4 py-3">Tier</th>
            <th className="px-4 py-3">Asset</th>
            <th className="px-4 py-3">Package</th>
            <th className="px-4 py-3">Status</th>
            <th className="px-4 py-3">Why it ranks here</th>
          </tr>
        </thead>
        <tbody className="divide-y-2 divide-border">
          {rows.map((f) => <Row key={f.id} f={f} />)}
        </tbody>
      </table>
    </div>
  );
}

/** Renders findings exactly in the order given. Never re-sorts. */
export function FindingsTable({ findings, groupByAsset = false }: { findings: FindingWithAsset[]; groupByAsset?: boolean }) {
  if (findings.length === 0) {
    return (
      <EmptyState image="/empty-no-results.svg" title="No findings">
        Nothing matches the current filters.
      </EmptyState>
    );
  }
  if (!groupByAsset) return <Table rows={findings} />;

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
          <h3 className="mb-2 font-mono text-sm font-semibold">{g.name} <span className="text-muted-foreground">({g.rows.length})</span></h3>
          <Table rows={g.rows} />
        </section>
      ))}
    </div>
  );
}
