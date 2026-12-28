import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import noAssetsArt from "../../design/Empty-State-No-Assets.svg";
import { Button } from "@/components/ui/button";
import { AssetList, type RescanNotice } from "@/components/vt/AssetList";
import { Icon } from "@/components/vt/Icons";
import { Banner, EmptyState, ErrorPanel, LiveStatus, Skeleton, errorMessage } from "@/components/vt/States";
import { useUser } from "@/lib/auth";
import { isOwnerless, services } from "@/services";

export const Route = createFileRoute("/_authed/assets/")({
  head: () => ({
    meta: [
      { title: "Assets — VulnTriage" },
      { name: "description", content: "Registered assets with owner, criticality, exposure and scan state." },
      { property: "og:title", content: "Assets — VulnTriage" },
      { property: "og:description", content: "Registered assets and who owns each fix." },
    ],
  }),
  component: Assets,
});

function RegisterLink() {
  return (
    <Button asChild>
      <Link to="/assets/new"><Icon name="plus" />Register asset</Link>
    </Button>
  );
}

function Assets() {
  const qc = useQueryClient();
  const user = useUser();
  const assets = useQuery({ queryKey: ["assets"], queryFn: () => services.listAssets() });
  const findings = useQuery({ queryKey: ["findings"], queryFn: () => services.listFindings() });
  const [notices, setNotices] = useState<Record<string, RescanNotice>>({});

  const counts = new Map<string, number>();
  findings.data?.forEach((f) => counts.set(f.assetId, (counts.get(f.assetId) ?? 0) + 1));
  function findingCount(assetId: string) {
    if (!findings.data) return findings.isError ? "unavailable" : "loading…";
    const n = counts.get(assetId) ?? 0;
    return n === 0 ? "none" : `${n} finding${n > 1 ? "s" : ""}`;
  }

  async function reScan(assetId: string) {
    let notice: RescanNotice;
    try {
      await services.reScan(assetId);
      notice = { ok: true, text: "Re-scan requested" };
    } catch (err) {
      notice = { ok: false, text: errorMessage(err) };
    }
    setNotices((n) => ({ ...n, [assetId]: notice }));
    await qc.invalidateQueries({ queryKey: ["assets"] });
  }

  const list = assets.data;
  const ownerless = list?.filter(isOwnerless) ?? [];
  const empty = list?.length === 0;

  return (
    <div className="flex flex-col gap-4 lg:gap-6">
      <LiveStatus>{list ? `${list.length} ${list.length === 1 ? "asset" : "assets"} loaded` : assets.isError ? "" : "Loading assets…"}</LiveStatus>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <div>
          <h1 className="type-h1">Assets</h1>
          <p className="type-small text-muted-foreground max-lg:hidden">Services and repositories scanned for vulnerable dependencies.</p>
        </div>
        {!empty && <RegisterLink />}
      </div>

      {assets.isError && (
        <ErrorPanel title={list ? "The assets could not be refreshed" : "The assets could not be loaded"} error={assets.error} onRetry={() => void assets.refetch()} />
      )}
      {findings.isError && (
        <ErrorPanel title={findings.data ? "The finding counts could not be refreshed" : "The finding counts could not be loaded"} error={findings.error} onRetry={() => void findings.refetch()} />
      )}

      {ownerless.length > 0 && (
        <Banner className="shadow-hard">
          {ownerless.length === 1 ? "1 asset has no owner" : `${ownerless.length} assets have no owner`}
          {`: ${ownerless.map((a) => a.name).join(", ")}. Owner notifications are held until an owner email is set.`}
        </Banner>
      )}

      {empty ? (
        <EmptyState image={noAssetsArt} title="No assets yet" text="Register a service to start dependency scanning.">
          <RegisterLink />
        </EmptyState>
      ) : list ? (
        <AssetList assets={list} findingCount={findingCount} notices={notices} onReScan={(id) => void reScan(id)} canChangeOwner={user?.role === "security lead"} />
      ) : (
        !assets.isError && <Skeleton />
      )}
    </div>
  );
}
