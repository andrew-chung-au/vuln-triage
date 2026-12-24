import { Link, Outlet, createFileRoute, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Brand } from "@/components/vt/Brand";
import { ThemeToggle } from "@/components/vt/ThemeToggle";
import { setUser, useUser } from "@/lib/auth";
import { services } from "@/services";

export const Route = createFileRoute("/_authed")({
  component: AuthedLayout,
});

const nav = "type-mono-sm rounded-md border-2 px-2 py-1 lg:type-mono lg:px-3 lg:py-1.5";
const inactive = { className: "border-transparent hover:border-border" };
const active = { className: "bg-accent text-accent-foreground" };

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
    } catch {
      // The session may already have expired; sign out here either way.
    }
    setUser(null);
    navigate({ to: "/login" });
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b-2 bg-card px-4 py-2 lg:px-8 lg:py-3">
        {/* On a narrow screen the name and Sign out wrap to a second line. */}
        <div className="mx-auto flex max-w-[1360px] flex-wrap items-center gap-x-1 gap-y-2 sm:gap-x-3">
          <Link to="/findings" aria-label="VulnTriage" className="mr-auto rounded-sm lg:mr-5" activeProps={{ "aria-current": undefined }}>
            <span aria-hidden="true" className="flex"><Brand /></span>
          </Link>
          <nav aria-label="Primary" className="flex gap-1 lg:mr-auto lg:gap-2">
            <Link to="/findings" className={nav} activeProps={active} inactiveProps={inactive}>Findings</Link>
            <Link to="/assets" className={nav} activeProps={active} inactiveProps={inactive}>Assets</Link>
          </nav>
          <ThemeToggle className="size-8 bg-background sm:order-2 lg:size-9" />
          <div className="flex w-full min-w-0 items-center justify-between gap-3 sm:contents">
            <span className="type-mono-sm min-w-0 sm:order-1 sm:max-w-48 lg:max-w-80">{user.displayName}</span>
            <Button variant="outline" size="sm" className="h-8 bg-background sm:order-3 lg:h-9" onClick={signOut}>Sign out</Button>
          </div>
        </div>
      </header>
      <main className="mx-auto flex w-full max-w-[1360px] flex-1 flex-col p-4 lg:p-8">
        <Outlet />
      </main>
    </div>
  );
}
