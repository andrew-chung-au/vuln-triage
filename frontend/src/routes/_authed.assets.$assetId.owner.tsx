import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { BackLink } from "@/components/vt/BackLink";
import { Banner, ErrorPanel, LiveStatus, Skeleton, errorMessage } from "@/components/vt/States";
import { useUser } from "@/lib/auth";
import { validateOwnerEmail } from "@/lib/validation";
import { ServiceError, isOwnerless, services, type Asset, type AssetUpdateInput } from "@/services";

export const Route = createFileRoute("/_authed/assets/$assetId/owner")({
  head: () => ({
    meta: [
      { title: "Change owner — VulnTriage" },
      { name: "description", content: "Set, change or clear the owner of an asset." },
      { property: "og:title", content: "Change owner — VulnTriage" },
      { property: "og:description", content: "Set, change or clear the owner of an asset." },
    ],
  }),
  component: ChangeOwner,
});

function ChangeOwner() {
  const { assetId } = Route.useParams();
  const user = useUser();
  const isLead = user?.role === "security lead";
  // An asset owner is not offered the form. The API refuses the change with 403 whatever the page shows.
  const { data: asset, isError, error, refetch } = useQuery({
    queryKey: ["asset", assetId],
    queryFn: () => services.getAsset(assetId),
    enabled: isLead,
  });
  const canRetry = !(error instanceof ServiceError && error.code === "not_found");

  return (
    <div className="flex max-w-xl flex-col gap-4 lg:gap-6">
      <BackLink to="/assets">Assets</BackLink>
      <LiveStatus>{asset ? "Asset loaded" : isError || !isLead ? "" : "Loading asset…"}</LiveStatus>
      <h1 className="type-h1">Change owner{asset ? <> of <span className="type-mono">{asset.name}</span></> : null}</h1>
      {!isLead ? (
        <p className="rounded-md border-2 bg-card p-4 text-muted-foreground shadow-hard">Only a security lead can change an asset's owner.</p>
      ) : asset ? (
        <OwnerForm key={asset.id} asset={asset} />
      ) : isError ? (
        <ErrorPanel title="The asset could not be loaded" error={error} onRetry={canRetry ? () => void refetch() : undefined}>
          <Link to="/assets" className="type-mono-sm rounded-sm underline underline-offset-4">Back to assets</Link>
        </ErrorPanel>
      ) : (
        <Skeleton />
      )}
    </div>
  );
}

const EMAIL_ERROR_ID = "owner-email-error";

/** Spaces at either end are removed; a blank value becomes null. */
const normalize = (value: string): string | null => value.trim() || null;

function OwnerForm({ asset }: { asset: Asset }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [ownerName, setOwnerName] = useState(asset.ownerName ?? "");
  const [ownerEmail, setOwnerEmail] = useState(asset.ownerEmail ?? "");
  // `email` is true when the message is about the email field, so the field can point to it.
  const [error, setError] = useState<{ text: string; email: boolean } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A second press before React re-renders must not send a second request.
  const sending = useRef(false);

  const clearsBoth = normalize(ownerName) === null && normalize(ownerEmail) === null;

  function edit(set: (value: string) => void) {
    return (e: React.ChangeEvent<HTMLInputElement>) => {
      set(e.target.value);
      setError(null);
      setNotice(null);
    };
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (sending.current) return;
    const invalid = validateOwnerEmail(ownerEmail);
    if (invalid) return setError({ text: invalid, email: true });
    // Only the owner fields that changed are sent.
    const change: AssetUpdateInput = {};
    const name = normalize(ownerName);
    const email = normalize(ownerEmail);
    if (name !== asset.ownerName) change.ownerName = name;
    if (email !== asset.ownerEmail) change.ownerEmail = email;
    if (Object.keys(change).length === 0) return setNotice("Nothing has changed.");
    sending.current = true;
    setBusy(true);
    try {
      await services.updateAsset(asset.id, change);
      await qc.invalidateQueries();
      navigate({ to: "/assets" });
    } catch (err) {
      setError({ text: errorMessage(err), email: false });
      sending.current = false;
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4 rounded-md border-2 bg-card p-4 shadow-hard lg:p-6">
      <p className="type-small text-muted-foreground">
        The change applies to the whole asset and every finding on it. An asset owner can accept risk only while their sign-in email matches the owner email.
      </p>
      <div className="space-y-1.5"><Label mono htmlFor="owner-name">Owner name</Label><Input id="owner-name" value={ownerName} onChange={edit(setOwnerName)} /></div>
      <div className="space-y-1.5"><Label mono htmlFor="owner-email">Owner email</Label><Input id="owner-email" type="text" placeholder="team@example.com" value={ownerEmail} aria-invalid={error?.email === true} aria-describedby={error?.email ? EMAIL_ERROR_ID : undefined} onChange={edit(setOwnerEmail)} /></div>
      {clearsBoth && (
        <Banner textClassName="type-small font-medium">
          {isOwnerless(asset) ? "This asset has no owner." : "Saving makes this asset ownerless."} Owner notifications are held until an owner email is set.
        </Banner>
      )}
      {error && <p role="alert" id={error.email ? EMAIL_ERROR_ID : undefined} className="type-small text-danger">{error.text}</p>}
      {notice && <p role="status" className="type-small text-muted-foreground">{notice}</p>}
      <div className="flex flex-col gap-2 sm:flex-row-reverse sm:border-t-2 sm:pt-3">
        <Button type="submit" disabled={busy}>Save owner</Button>
        <Button asChild variant="outline">
          <Link to="/assets">Cancel</Link>
        </Button>
      </div>
    </form>
  );
}
