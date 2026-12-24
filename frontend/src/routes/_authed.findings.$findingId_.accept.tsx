import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { BackLink } from "@/components/vt/BackLink";
import { TierBadge, formatVersions } from "@/components/vt/Badges";
import { Banner, ErrorPanel, LiveStatus, Skeleton, errorMessage } from "@/components/vt/States";
import { validateRiskReason } from "@/lib/validation";
import { ServiceError, services, type FindingWithAsset } from "@/services";

export const Route = createFileRoute("/_authed/findings/$findingId_/accept")({
  head: () => ({
    meta: [
      { title: "Accept risk — VulnTriage" },
      { name: "description", content: "Record a reasoned risk acceptance for a finding." },
      { property: "og:title", content: "Accept risk — VulnTriage" },
      { property: "og:description", content: "Record a reasoned risk acceptance for a finding." },
    ],
  }),
  component: Accept,
});

function Accept() {
  const { findingId } = Route.useParams();
  const { data: f, isError, error, refetch } = useQuery({ queryKey: ["finding", findingId], queryFn: () => services.getFinding(findingId) });
  const canRetry = !(error instanceof ServiceError && error.code === "not_found");

  return (
    // Equal space above and below centres the card. The back link is in the space
    // above, which never gets smaller than the link, so the card cannot cover it.
    <div className="grid flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(auto,1fr)_auto_minmax(0,1fr)]">
      <div className="pb-4">
        <LiveStatus>{f ? "Finding loaded" : isError ? "" : "Loading finding…"}</LiveStatus>
        <BackLink to="/findings/$findingId" params={{ findingId }}>Back to finding</BackLink>
      </div>
      <div className="mx-auto w-full max-w-lg">
        {f ? (
          <div className="flex flex-col gap-4 rounded-md border-2 bg-card p-6 shadow-hard lg:gap-6 lg:p-8">
            <header className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 flex-col gap-1">
                <h1 className="type-h1">Accept risk</h1>
                <p className="type-mono-sm text-muted-foreground">{f.package}@{formatVersions(f.dependencies)} on {f.asset.name} · {f.vulnerabilityId}</p>
              </div>
              <TierBadge tier={f.tier} />
            </header>
            {f.status === "open" ? <AcceptForm f={f} /> : <p className="text-muted-foreground">Only open findings can be risk accepted.</p>}
          </div>
        ) : isError ? (
          <div className="flex flex-col gap-4">
            <h1 className="type-h1">Accept risk</h1>
            <ErrorPanel title="The finding could not be loaded" error={error} onRetry={canRetry ? () => void refetch() : undefined}>
              <Link to="/findings" className="type-mono-sm rounded-sm underline underline-offset-4">Back to findings</Link>
            </ErrorPanel>
          </div>
        ) : (
          <Skeleton />
        )}
      </div>
    </div>
  );
}

function AcceptForm({ f }: { f: FindingWithAsset }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const v = validateRiskReason(reason);
    if (v) return setError(v);
    setBusy(true);
    try {
      await services.acceptRisk(f.id, reason);
      await qc.invalidateQueries();
      navigate({ to: "/findings/$findingId", params: { findingId: f.id } });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <>
      <Banner textClassName="type-small font-medium">This is a human decision recorded permanently in the audit trail with your identity and timestamp.</Banner>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="reason" className="font-mono text-xs/4 font-medium">Reason (required)</Label>
          <Textarea id="reason" rows={4} value={reason} aria-invalid={error !== null} onChange={(e) => { setReason(e.target.value); setError(null); }} />
        </div>
        {error && <p role="alert" className="type-small text-danger">{error}</p>}
        <div className="flex flex-col gap-2 sm:flex-row-reverse sm:border-t-2 sm:pt-3">
          <Button type="submit" disabled={busy}>Accept risk</Button>
          <Button asChild variant="outline">
            <Link to="/findings/$findingId" params={{ findingId: f.id }}>Cancel</Link>
          </Button>
        </div>
      </form>
    </>
  );
}
