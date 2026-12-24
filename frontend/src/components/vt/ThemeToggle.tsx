import { setTheme, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Icon } from "./Icons";

/** Each page shows exactly one. The switch state says whether dark mode is on. */
export function ThemeToggle({ className }: { className?: string }) {
  const dark = useTheme() === "dark";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Dark mode"
      onClick={() => setTheme(dark ? "light" : "dark")}
      className={cn(
        "inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-md border-2 bg-card text-foreground hover:bg-muted",
        className,
      )}
    >
      <Icon name={dark ? "sun" : "moon"} className="size-[18px]" />
    </button>
  );
}
