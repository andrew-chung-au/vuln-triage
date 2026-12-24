import { useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { validateAssetName, validateOwnerEmail, validateRepositoryUrl } from "@/lib/validation";
import { ServiceError, services, type Criticality } from "@/services";

export const Route = createFileRoute("/_authed/assets/new")({
  head: () => ({
    meta: [
      { title: "Register asset — VulnTriage" },
      { name: "description", content: "Register a new asset for dependency scanning." },
      { property: "og:title", content: "Register asset — VulnTriage" },
      { property: "og:description", content: "Register a new asset for dependency scanning." },
    ],
  }),
  component: NewAsset,
});

function NewAsset() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [criticality, setCriticality] = useState<Criticality>("medium");
  const [internetFacing, setInternetFacing] = useState(false);
  const [repositoryUrl, setRepositoryUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const v = validateAssetName(name);
    if (v) return setError(v);
    const invalid = validateOwnerEmail(ownerEmail) ?? validateRepositoryUrl(repositoryUrl);
    if (invalid) return setError(invalid);
    try {
      await services.registerAsset({ name, ownerName, ownerEmail, criticality, internetFacing, repositoryUrl });
      await qc.invalidateQueries({ queryKey: ["assets"] });
      navigate({ to: "/assets" });
    } catch (err) {
      setError(err instanceof ServiceError ? err.message : "Something went wrong.");
    }
  }

  return (
    <div className="flex max-w-xl flex-col gap-4 lg:gap-6">
      <Link to="/assets" className="type-mono-sm w-fit rounded-sm text-muted-foreground hover:text-foreground hover:underline">← Assets</Link>
      <h1 className="type-h1">Register asset</h1>
      <form onSubmit={submit} className="flex flex-col gap-4 rounded-md border-2 bg-card p-4 shadow-hard lg:p-6">
        <div className="space-y-1.5"><Label htmlFor="name">Name (required)</Label><Input id="name" className="font-mono" value={name} onChange={(e) => { setName(e.target.value); setError(null); }} /></div>
        <div className="space-y-1.5"><Label htmlFor="owner-name">Owner name (optional)</Label><Input id="owner-name" value={ownerName} onChange={(e) => setOwnerName(e.target.value)} /></div>
        <div className="space-y-1.5"><Label htmlFor="owner-email">Owner email (optional)</Label><Input id="owner-email" type="text" placeholder="team@example.com" value={ownerEmail} onChange={(e) => setOwnerEmail(e.target.value)} /></div>
        <div className="space-y-1.5">
          <Label htmlFor="crit">Criticality</Label>
          <Select id="crit" value={criticality} onChange={(e) => setCriticality(e.target.value as Criticality)}>
            {(["low", "medium", "high", "critical"] as const).map((c) => <option key={c} value={c}>{c}</option>)}
          </Select>
        </div>
        <label className="flex w-fit cursor-pointer items-center gap-2 text-[13px] font-semibold"><input type="checkbox" className="size-4 cursor-pointer" checked={internetFacing} onChange={(e) => setInternetFacing(e.target.checked)} /> Internet-facing</label>
        <div className="space-y-1.5"><Label htmlFor="repo">Repository URL</Label><Input id="repo" type="text" className="font-mono" placeholder="https://github.com/owner/repo" value={repositoryUrl} onChange={(e) => { setRepositoryUrl(e.target.value); setError(null); }} /></div>
        {error && <p role="alert" className="type-small text-danger">{error}</p>}
        <Button type="submit">Register</Button>
      </form>
    </div>
  );
}
