import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

/** The package-cube mark plus the stacked "Vuln / Triage" wordmark from the design. */
export function Logo({ size = "sm", className }: { size?: "sm" | "lg"; className?: string }) {
  const big = size === "lg";
  return (
    <span className={cn("flex shrink-0 items-center", big ? "gap-3" : "gap-2", className)}>
      <img src="/logo-mark.svg" alt="" className={big ? "size-16" : "size-9"} />
      <span className="flex flex-col font-mono font-extrabold leading-none">
        <span className={cn("text-outline", big ? "text-[28px]" : "text-[15px]")}>Vuln</span>
        <span
          className={cn(
            "w-fit rounded-sm bg-brand px-1 leading-tight text-brand-foreground",
            big ? "px-1.5 py-0.5 text-[28px]" : "text-[15px]",
          )}
        >
          Triage
        </span>
      </span>
    </span>
  );
}

const THEME_KEY = "vulntriage-theme";

/** Light/dark switch. The choice is saved in localStorage; index.html applies it before first paint. */
export function ThemeToggle({ className }: { className?: string }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  function toggle() {
    const next = !dark;
    setDark(next);
    try {
      localStorage.setItem(THEME_KEY, next ? "dark" : "light");
    } catch {
      // Storage can be unavailable (private mode); the toggle still works for this visit.
    }
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label="Toggle color theme"
      aria-pressed={dark}
      className={cn(
        "inline-flex size-9 cursor-pointer items-center justify-center rounded-md border-2 border-border bg-background",
        className,
      )}
    >
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {dark ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </>
        ) : (
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
        )}
      </svg>
    </button>
  );
}
