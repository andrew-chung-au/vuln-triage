import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Brand, PackageCubes } from "@/components/vt/Brand";
import { ThemeToggle } from "@/components/vt/ThemeToggle";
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

const TAGLINE = "Fix what attackers actually exploit.";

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
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="flex flex-col justify-between gap-6 p-4 lg:border-r-2 lg:p-8">
        <header className="type-mono-sm flex items-center justify-between text-muted-foreground">
          {/* Hidden from screen readers: the logo below already says the name. */}
          <span aria-hidden="true">VULNTRIAGE // AUTH</span>
          <ThemeToggle className="ml-auto shadow-hard" />
        </header>

        <main className="mx-auto w-full max-w-md">
          <div className="flex flex-col gap-4 rounded-md border-2 bg-card p-6 shadow-hard lg:gap-6 lg:p-8">
            <Brand size="lg" />
            <div className="flex flex-col gap-1">
              <h1 className="type-h1 max-lg:sr-only">Sign in to VulnTriage</h1>
              <p className="type-h1 lg:hidden">{TAGLINE}</p>
              <p className="type-small text-muted-foreground max-lg:hidden">Enter your username and password to see the ranked findings.</p>
            </div>
            <form onSubmit={submit} className="flex flex-col gap-4">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="u">Username</Label>
                <Input id="u" className="font-mono" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="p">Password</Label>
                <Input id="p" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
              </div>
              {error && <p role="alert" className="type-small text-danger">{error}</p>}
              <Button type="submit" className="w-full" disabled={busy}>Sign in</Button>
            </form>
          </div>
        </main>

        <footer className="type-mono-sm text-muted-foreground">CISA KEV + EPSS</footer>
      </div>

      <aside className="hidden flex-col items-center justify-center gap-8 bg-muted p-12 lg:flex dark:bg-card">
        <PackageCubes className="h-auto w-80" />
        <p className="type-display max-w-md text-center text-balance">{TAGLINE}</p>
      </aside>
    </div>
  );
}
