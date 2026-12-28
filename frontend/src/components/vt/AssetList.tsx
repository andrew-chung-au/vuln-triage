import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { useCardLayout } from "@/hooks/use-card-layout";
import { cn } from "@/lib/utils";
import { isOwnerless, type Asset, type ScanStatus } from "@/services";
import { Flag, formatDate, type FlagTone } from "./Badges";

const SCAN_TONE: Record<ScanStatus, FlagTone> = {
  "not yet scanned": "quiet",
  "scan failed": "danger",
  "scanned, findings": "success",
  "scanned, incomplete": "caution",
  "scanned, clean": "success",
};

export type RescanNotice = { ok: boolean; text: string };

interface AssetListProps {
  assets: Asset[];
  /** The text for an asset's finding count, such as "2 findings", "none" or "unavailable". */
  findingCount: (assetId: string) => string;
  notices: Record<string, RescanNotice>;
  onReScan: (assetId: string) => void;
  /** True for a security lead. The API refuses everyone else with 403; hiding the control is only a convenience. */
  canChangeOwner: boolean;
}

type ItemProps = {
  asset: Asset;
  count: string;
  notice: RescanNotice | undefined;
  onReScan: (assetId: string) => void;
  canChangeOwner: boolean;
};

function Owner({ asset }: { asset: Asset }) {
  if (isOwnerless(asset)) return <Flag tone="notice">ownerless</Flag>;
  return (
    // break-words, not the page's "anywhere": an email breaks only when it cannot fit on one line,
    // so the table gives the Owner column room for it instead of splitting it mid-word.
    <span className="type-small break-words">
      <span>{asset.ownerName ?? "—"}</span>
      <span className="block text-muted-foreground">{asset.ownerEmail ?? "—"}</span>
    </span>
  );
}

function InternetFacing({ asset }: { asset: Asset }) {
  return asset.internetFacing ? <Flag tone="danger">yes</Flag> : <span className="type-small text-muted-foreground">no</span>;
}

function Scan({ asset }: { asset: Asset }) {
  return (
    <div className="type-small flex flex-col gap-1 text-muted-foreground">
      <Flag tone={SCAN_TONE[asset.scanStatus]}>{asset.scanStatus}</Flag>
      {asset.scanFailureReason && <span className="text-foreground">{asset.scanFailureReason}</span>}
      {asset.scanWarnings.length > 0 && (
        <ul className="flex flex-col gap-1">
          {asset.scanWarnings.map((w, i) => <li key={i}>{w.file}{w.line !== null ? `:${w.line}` : ""} {w.message}</li>)}
        </ul>
      )}
      <span>{asset.lastScanAt ? `Last scan ${formatDate(asset.lastScanAt)}` : "Never scanned"}</span>
    </div>
  );
}

function ReScan({ asset, notice, onReScan, canChangeOwner }: Omit<ItemProps, "count">) {
  return (
    <>
      {/* Side by side from 1280 px. Narrower tables stack them, so the table never overflows its frame. */}
      <div className="flex flex-wrap gap-2 xl:flex-nowrap">
        {canChangeOwner && (
          <Button asChild variant="outline" size="sm">
            <Link to="/assets/$assetId/owner" params={{ assetId: asset.id }} aria-label={`Change owner of ${asset.name}`}>Change owner</Link>
          </Button>
        )}
        <Button variant="outline" size="sm" onClick={() => onReScan(asset.id)} aria-label={`Re-scan ${asset.name}`}>Re-scan</Button>
      </div>
      {notice && (
        <p role={notice.ok ? "status" : "alert"} className={cn("type-small mt-1.5", notice.ok ? "text-muted-foreground" : "text-danger")}>
          {notice.text}
        </p>
      )}
    </>
  );
}

const cell = "px-3 py-3 align-top xl:px-4";
const shortCell = `${cell} type-mono-sm whitespace-nowrap`;

function Row({ asset, count, ...rescan }: ItemProps) {
  return (
    <tr className={isOwnerless(asset) ? "bg-row-warning" : undefined}>
      {/* break-words: a name breaks at its hyphens, not mid-word, when the table is narrow. */}
      <td className={cn(cell, "type-mono break-words")}>{asset.name}</td>
      <td className={cell} data-testid={`asset-scan-${asset.id}`}><Scan asset={asset} /></td>
      <td className={shortCell}>{asset.criticality}</td>
      <td className={cell}><InternetFacing asset={asset} /></td>
      <td className={cell} data-testid={`asset-owner-${asset.id}`}><Owner asset={asset} /></td>
      <td className={shortCell}>{count}</td>
      <td className={cell}><ReScan asset={asset} {...rescan} /></td>
    </tr>
  );
}

function Field({ label, testId, children }: { label: string; testId?: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-2">
      <dt className="type-mono-sm text-muted-foreground">{label}</dt>
      <dd className="type-mono-sm" data-testid={testId}>{children}</dd>
    </div>
  );
}

function Card({ asset, count, ...rescan }: ItemProps) {
  return (
    <li className={cn("flex flex-col gap-3 rounded-md border-2 p-4 shadow-hard", isOwnerless(asset) ? "bg-row-warning" : "bg-card")}>
      <h2 className="type-mono">{asset.name}</h2>
      <dl className="flex flex-col gap-2">
        <Field label="Scan status" testId={`asset-scan-${asset.id}`}><Scan asset={asset} /></Field>
        <Field label="Criticality">{asset.criticality}</Field>
        <Field label="Internet-facing"><InternetFacing asset={asset} /></Field>
        <Field label="Owner" testId={`asset-owner-${asset.id}`}><Owner asset={asset} /></Field>
        <Field label="Findings">{count}</Field>
      </dl>
      <div><ReScan asset={asset} {...rescan} /></div>
    </li>
  );
}

const COLUMNS = ["Asset", "Scan status", "Criticality", "Internet-facing", "Owner", "Findings", "Actions"];

/** The assets as a table, or as cards on a narrow screen. */
export function AssetList({ assets, findingCount, notices, onReScan, canChangeOwner }: AssetListProps) {
  const cards = useCardLayout();
  const items = assets.map((asset) => ({ key: asset.id, asset, count: findingCount(asset.id), notice: notices[asset.id], onReScan, canChangeOwner }));

  if (cards) {
    return (
      <ul role="list" aria-label="Assets" className="grid gap-3 md:grid-cols-2">
        {items.map(({ key, ...item }) => <Card key={key} {...item} />)}
      </ul>
    );
  }
  return (
    <div className="rounded-md border-2 bg-card shadow-hard">
      <table aria-label="Assets" className="w-full border-collapse">
        <thead className="border-b-2 bg-muted">
          <tr>
            {COLUMNS.map((c) => <th key={c} scope="col" className="type-mono-sm whitespace-nowrap px-3 py-3 text-left xl:px-4">{c}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y-2 divide-border">
          {items.map(({ key, ...item }) => <Row key={key} {...item} />)}
        </tbody>
      </table>
    </div>
  );
}
