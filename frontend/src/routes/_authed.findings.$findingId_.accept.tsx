import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { formatVersions } from "@/components/vt/Badges";
import { validateRiskReason } from "@/lib/validation";
import { ServiceError, services } from "@/services";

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
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: f, isLoading, error: loadError } = useQuery({ queryKey: ["finding", findingId], queryFn: () => services.getFinding(findingId) });
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const v = validateRiskReason(reason);
    if (v) return setError(v);
    setBusy(true);
    try {
      await services.acceptRisk(findingId, reason);
      await qc.invalidateQueries();
      navigate({ to: "/findings/$findingId", params: { findingId } });
    } catch (err) {
      setError(err instanceof ServiceError ? err.message : "Something went wrong.");
      setBusy(false);
    }
  }

  return (
    <div className="max-w-xl space-y-6">
      <Link to="/findings/$findingId" params={{ findingId }} className="font-mono text-xs text-muted-foreground hover:text-foreground">← Back to finding</Link>
      <h1 className="font-mono text-[22px] font-bold leading-7 tracking-tight">Accept risk</h1>
      {isLoading ? <p className="text-sm text-muted-foreground">Loading…</p>
        : loadError || !f ? (
          <p role="alert">
            {loadError instanceof ServiceError ? loadError.message : "Something went wrong."}{" "}
            <Link to="/findings" className="font-semibold underline">Back to findings</Link>
          </p>
        ) : f.status !== "open" ? (
          <p className="text-sm text-muted-foreground">Only open findings can be risk accepted.</p>
        ) : (
          <form onSubmit={submit} className="space-y-4 rounded-md border-2 bg-card p-6 brutal-shadow">
            <p className="text-sm"><span className="font-mono">{f.package}@{formatVersions(f.dependencies)}</span> on {f.asset.name} · {f.vulnerabilityId}</p>
            <div className="space-y-1.5">
              <Label htmlFor="reason">Reason (required)</Label>
              <Textarea id="reason" rows={4} value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} />
            </div>
            {error && <p role="alert" className="text-sm font-medium text-destructive">{error}</p>}
            <Button type="submit" disabled={busy}>Accept risk</Button>
          </form>
        )}
    </div>
  );
}
