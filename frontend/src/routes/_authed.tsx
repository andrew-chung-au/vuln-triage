import { Link, Outlet, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Logo, ThemeToggle } from "@/components/vt/Brand";
import { setUser, useUser } from "@/lib/auth";
import { services } from "@/services";

export const Route = createFileRoute("/_authed")({
  component: AuthedLayout,
});

function AuthedLayout() {
  const user = useUser();
  const navigate = useNavigate();

  useEffect(() => {
    if (user === null) navigate({ to: "/login" });
  }, [user, navigate]);

  if (!user) return null;

  async function signOut() {
    try {
      await services.logout();
    } finally {
      setUser(null);
      navigate({ to: "/login" });
    }
  }

  const nav =
    "rounded-md border-2 border-transparent px-3 py-1.5 font-mono text-[13px] font-semibold hover:border-border";
  const active = {
    className:
      "rounded-md border-2 border-border bg-primary px-3 py-1.5 font-mono text-[13px] font-semibold text-primary-foreground",
  };

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b-2 bg-card">
        <div className="mx-auto flex max-w-[1360px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-3 sm:px-8">
          <div className="flex flex-wrap items-center gap-x-8 gap-y-2">
            <Link to="/findings" aria-label="VulnTriage home">
              <Logo />
            </Link>
            <nav aria-label="Primary" className="flex gap-2">
              <Link to="/findings" className={nav} activeProps={active}>Findings</Link>
              <Link to="/assets" className={nav} activeProps={active} activeOptions={{ exact: true }}>Assets</Link>
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="font-mono text-xs">{user.displayName}</span>
            <ThemeToggle />
            <Button variant="outline" size="sm" onClick={signOut}>Sign out</Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1360px] px-4 py-6 sm:px-8 sm:py-8">
        <Outlet />
      </main>
    </div>
  );
}
