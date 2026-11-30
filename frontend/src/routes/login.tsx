import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Logo, ThemeToggle } from "@/components/vt/Brand";
import { setUser } from "@/lib/auth";
import { ServiceError, services } from "@/services";

export const Route = createFileRoute("/login")({
  head: () => ({
    meta: [
      { title: "Sign in — VulnTriage" },
      { name: "description", content: "Sign in to VulnTriage to triage vulnerable dependencies by exploit risk." },
      { property: "og:title", content: "Sign in — VulnTriage" },
      { property: "og:description", content: "Rank vulnerable dependencies by real-world exploit risk." },
    ],
  }),
  component: Login,
});

function Login() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await services.login(username, password);
      setUser(user);
      navigate({ to: "/findings" });
    } catch (err) {
      setError(err instanceof ServiceError ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 lg:grid-cols-2">
      <main className="flex flex-col justify-between gap-8 border-b-2 p-6 sm:p-8 lg:border-b-0 lg:border-r-2">
        <header className="flex items-center justify-between">
          <span className="font-mono text-xs text-muted-foreground">VULNTRIAGE // AUTH</span>
          <ThemeToggle className="brutal-shadow" />
        </header>

        <article className="mx-auto flex w-full max-w-md flex-col gap-6 rounded-md border-2 bg-card p-6 brutal-shadow sm:p-8">
          <Logo size="lg" />
          <header className="space-y-1">
            <h1 className="font-mono text-[22px] font-bold leading-7 tracking-tight">Sign in to VulnTriage</h1>
            <p className="text-[13px] text-muted-foreground">Rank vulnerable dependencies by exploit risk.</p>
          </header>
          <form onSubmit={submit} className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label htmlFor="u">Username</Label>
              <Input id="u" className="font-mono" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="p">Password</Label>
              <Input id="p" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
            </div>
            {error && <p role="alert" className="text-sm font-medium text-destructive">{error}</p>}
            <Button type="submit" className="w-full" disabled={busy}>Sign in</Button>
          </form>
        </article>

        <footer className="flex items-center justify-between font-mono text-xs text-muted-foreground">
          <span>CISA KEV + EPSS</span>
        </footer>
      </main>

      <aside className="hidden flex-col items-center justify-center gap-8 bg-secondary p-12 lg:flex" aria-hidden="true">
        <PackageStack />
        <p className="max-w-md text-balance text-center font-mono text-[28px] font-extrabold leading-[34px] tracking-tight">
          Fix what attackers actually exploit.
        </p>
      </aside>
    </div>
  );
}

const CUBES = [
  { y: 240, fill: "#9E9B93", top: "#B8B5AD", side: "#7D7A72", label: "P4", text: "#111111", size: 22 },
  { y: 146, fill: "#F26B21", top: "#FF8A47", side: "#CC5210", label: "P2", text: "#111111", size: 22 },
  { y: 52, fill: "#D7263D", top: "#F03E56", side: "#A8182B", label: "P1", text: "#FFFFFF", size: 26 },
];

/** Ranked stack of package cubes from the login design, P1 on top. */
function PackageStack() {
  return (
    <svg viewBox="0 0 360 380" className="h-auto w-80" xmlns="http://www.w3.org/2000/svg">
      {CUBES.map((c) => (
        <g key={c.label} transform={`translate(90, ${c.y})`}>
          <polygon points="90,0 170,44 170,104 90,148 10,104 10,44" fill={c.fill} stroke="#111111" strokeWidth="4" strokeLinejoin="round" />
          <polygon points="90,4 166,46 90,88 14,46" fill={c.top} />
          <polygon points="90,88 166,46 166,102 90,144" fill={c.side} />
          <text x="90" y="58" textAnchor="middle" fontFamily="'JetBrains Mono', monospace" fontWeight="800" fontSize={c.size} fill={c.text}>
            {c.label}
          </text>
        </g>
      ))}
    </svg>
  );
}
