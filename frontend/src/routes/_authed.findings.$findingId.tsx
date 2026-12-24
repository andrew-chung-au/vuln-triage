import { useQuery } from "@tanstack/react-query";
import { Link, createFileRoute } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { AffectedRanges } from "@/components/vt/AffectedRanges";
import { AuditTrail } from "@/components/vt/AuditTrail";
import { BackLink } from "@/components/vt/BackLink";
import { Flag, KevFlag, StatusBadge, TierBadge, formatDate, formatEpss, formatVersions } from "@/components/vt/Badges";
import { Icon, type IconName } from "@/components/vt/Icons";
import { Panel } from "@/components/vt/Panel";
import { ErrorPanel, LiveStatus, Skeleton } from "@/components/vt/States";
import { cn } from "@/lib/utils";
import { STATUS_LABEL, ServiceError, isOwnerless, services, type FindingWithAsset } from "@/services";

export const Route = createFileRoute("/_authed/findings/$findingId")({
  head: () => ({
    meta: [
      { title: "Finding detail — VulnTriage" },
      { name: "description", content: "Vulnerability ids, affected ranges, brief, exploit signals and audit trail." },
      { property: "og:title", content: "Finding detail — VulnTriage" },
      { property: "og:description", content: "Full context for a vulnerable dependency finding." },
    ],
  }),
  component: Detail,
});

function Detail() {
  const { findingId } = Route.useParams();
  const { data: f, isError, error, refetch } = useQuery({ queryKey: ["finding", findingId], queryFn: () => services.getFinding(findingId) });
  const canRetry = !(error instanceof ServiceError && error.code === "not_found");

  return (
    <div className="flex flex-col gap-4 lg:gap-6">
      <LiveStatus>{f ? "Finding loaded" : isError ? "" : "Loading finding…"}</LiveStatus>
      {(f || !isError) && (
        <BackLink to="/findings">Findings</BackLink>
      )}
      {isError && (
        <ErrorPanel title={f ? "The finding could not be refreshed" : "The finding could not be loaded"} error={error} onRetry={canRetry ? () => void refetch() : undefined}>
          <Link to="/findings" className="type-mono-sm rounded-sm underline underline-offset-4">Back to findings</Link>
        </ErrorPanel>
      )}
      {f ? <Finding f={f} /> : !isError && <Skeleton rows={6} />}
    </div>
  );
}

function Finding({ f }: { f: FindingWithAsset }) {
  return (
    <>
      <Header f={f} />
      <div className="grid items-start gap-4 lg:grid-cols-3 lg:gap-6">
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-2 lg:gap-6">
          <WhyThisRank f={f} />
          <Versions f={f} />
          <Panel title="Brief"><Brief f={f} /></Panel>
          <Panel title="Audit trail"><AuditTrail entries={f.auditTrail} /></Panel>
        </div>
        <div className="flex min-w-0 flex-col gap-4 lg:gap-6">
          <Metadata f={f} />
          <Identifiers f={f} />
        </div>
      </div>
    </>
  );
}

function Header({ f }: { f: FindingWithAsset }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 lg:border-b-2 lg:pb-4">
      <div className="flex min-w-0 flex-col gap-2 lg:flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <div className="flex min-w-0 items-center gap-3">
            <TierBadge tier={f.tier} size="lg" />
            <h1 className="type-h2 min-w-0 lg:type-h1">{f.package} · {f.vulnerabilityId}</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={f.status} />
            {f.kev === "KEV: listed" && <KevFlag kev={f.kev} stale={f.kevStale} />}
            {f.stale && <Flag tone="warning">stale</Flag>}
            {f.signalsChanged && <Flag tone="warning">signals changed</Flag>}
          </div>
        </div>
        {f.status === "withdrawn" && (
          <p className="type-small text-muted-foreground">
            This vulnerability was withdrawn: it left its advisory feed.
            {f.statusBeforeWithdrawal && ` Status before withdrawal: ${STATUS_LABEL[f.statusBeforeWithdrawal]}.`}
          </p>
        )}
      </div>
      {f.status === "open" && (
        <div className="flex w-full flex-col gap-1.5 lg:w-auto lg:items-end">
          <Button asChild>
            <Link to="/findings/$findingId/accept" params={{ findingId: f.id }}>Accept risk</Link>
          </Button>
          <p className="type-small text-muted-foreground">Accepting risk is a human decision recorded in the audit trail.</p>
        </div>
      )}
    </header>
  );
}

/** A tick only marks a signal that raises the rank; "no" and "n/a" values never have one. */
function Signal({ raised, icon, children }: { raised: boolean; icon?: IconName; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-2 rounded-md lg:border-2 lg:bg-background lg:p-3">
      <Icon name={icon ?? (raised ? "boxChecked" : "boxEmpty")} className={cn("size-[18px]", raised ? "text-danger" : "text-muted-foreground")} />
      <span className="type-mono-sm min-w-0">{children}</span>
    </li>
  );
}

function WhyThisRank({ f }: { f: FindingWithAsset }) {
  return (
    <Panel title="Why this rank">
      <p data-testid="rank-reason">{f.rankReason}</p>
      <ul className="grid gap-2 sm:grid-cols-2 lg:gap-3">
        <Signal raised={f.kev === "KEV: listed"}>{f.kev}{f.kevStale ? " (stale)" : ""}</Signal>
        <Signal raised={false} icon="gauge">{formatEpss(f.epss)}{f.epssStale ? " (stale)" : ""}</Signal>
        <Signal raised={f.asset.internetFacing}>internet-facing: {f.asset.internetFacing ? "yes" : "no"}</Signal>
        <Signal raised={f.asset.criticality === "critical"}>criticality: {f.asset.criticality}</Signal>
      </ul>
    </Panel>
  );
}

function VersionBox({ title, fixed, className, children }: { title: string; fixed?: boolean; className?: string; children: React.ReactNode }) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5 rounded-md border-2 p-3", fixed && "bg-fixed text-fixed-foreground", className)}>
      <h3 className={cn("type-mono-sm uppercase", !fixed && "text-muted-foreground")}>{title}</h3>
      {children}
    </div>
  );
}

function Versions({ f }: { f: FindingWithAsset }) {
  return (
    <Panel title="Version remediation">
      <div className="grid gap-3 sm:grid-cols-3">
        <VersionBox title="Installed">
          <ul data-testid="dependencies" className="flex flex-col gap-2">
            {f.dependencies.map((d, i) => (
              <li key={i} className="flex flex-col gap-0.5">
                <span className="type-mono text-danger">{f.package}@{d.version ?? "version unknown"}</span>
                <span className="type-small text-muted-foreground">{d.sourceFile} · {d.direct ? "direct" : "transitive"}</span>
              </li>
            ))}
          </ul>
        </VersionBox>
        <VersionBox title={f.affectedRanges.length === 1 ? "Affected range" : "Affected ranges"} className="bg-background">
          <AffectedRanges ranges={f.affectedRanges} />
        </VersionBox>
        {f.fixedVersion ? (
          <VersionBox title="Fixed version" fixed>
            <span className="type-h2">{f.fixedVersion}</span>
          </VersionBox>
        ) : (
          <VersionBox title="Fixed version">
            <span className="type-mono text-danger">no fixed version</span>
          </VersionBox>
        )}
      </div>
    </Panel>
  );
}

function Brief({ f }: { f: FindingWithAsset }) {
  const affected = `Package ${f.package} ${formatVersions(f.dependencies)} · ${f.vulnerabilityId}`;
  if (f.briefStatus === "available" && f.brief) {
    return (
      <div className="flex flex-col gap-2">
        <p className="font-semibold">{f.brief.summary}</p>
        <p><span className="text-muted-foreground">Impact: </span>{f.brief.impact}</p>
        <p><span className="text-muted-foreground">Remediation: </span>{f.brief.remediation}</p>
        <p><span className="text-muted-foreground">Fix version: </span>{f.brief.fixVersion ?? "none"}</p>
        <p><span className="text-muted-foreground">Advisory: </span><a href={f.brief.referenceLink} target="_blank" rel="noreferrer" className="rounded-sm underline underline-offset-4">{f.brief.referenceLink}</a></p>
      </div>
    );
  }
  if (f.briefStatus === "pending") {
    return (
      <div className="flex flex-col gap-2" data-testid="brief-pending">
        <Flag>brief pending</Flag>
        <p className="text-muted-foreground">The brief has not been generated yet. Check back after the next scan.</p>
        <p className="text-muted-foreground">{affected}</p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2" data-testid="brief-unavailable">
      <Flag tone="warning">brief unavailable</Flag>
      <p className="text-muted-foreground">{affected}</p>
    </div>
  );
}

function Fact({ label, testId, children }: { label: string; testId?: string; children: React.ReactNode }) {
  return (
    <div className="type-mono-sm flex justify-between gap-4 border-b py-1.5 last:border-b-0">
      <dt className="shrink-0 uppercase text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right" data-testid={testId}>{children}</dd>
    </div>
  );
}

function Metadata({ f }: { f: FindingWithAsset }) {
  const { asset } = f;
  return (
    <Panel title="Metadata">
      <dl>
        <Fact label="Asset">{asset.name}</Fact>
        <Fact label="Ecosystem">{f.ecosystem}</Fact>
        <Fact label="Owner" testId="asset-owner">
          {isOwnerless(asset) ? <Flag tone="warning">ownerless</Flag> : (
            <>
              <span>{asset.ownerName ?? "—"}</span>
              <span className="block text-muted-foreground">{asset.ownerEmail ?? "—"}</span>
            </>
          )}
        </Fact>
        <Fact label="Criticality">{asset.criticality}</Fact>
        <Fact label="Internet-facing">{asset.internetFacing ? "yes" : "no"}</Fact>
        <Fact label="First detected">{formatDate(f.firstDetectedAt)}</Fact>
        {f.status === "fixed" && f.fixedAt && <Fact label="Fixed at">{formatDate(f.fixedAt)}</Fact>}
        {f.stale && <Fact label="Stale since">{f.staleSince ? formatDate(f.staleSince) : "an unknown time"}</Fact>}
      </dl>
    </Panel>
  );
}

function Identifiers({ f }: { f: FindingWithAsset }) {
  return (
    <Panel title="Identifiers">
      <div className="type-mono-sm flex flex-col gap-1.5">
        <p className="type-mono">{f.vulnerabilityId}</p>
        <p className="text-muted-foreground">CVE: {f.cveId ?? "none"}</p>
        {f.aliases.length ? (
          <ul className="flex flex-col gap-1.5 text-muted-foreground">{f.aliases.map((a) => <li key={a}>alias: {a}</li>)}</ul>
        ) : <p className="text-muted-foreground">No aliases</p>}
      </div>
    </Panel>
  );
}
