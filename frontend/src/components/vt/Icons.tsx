import { cn } from "@/lib/utils";

/** Decorative line icons: always hidden from screen readers, always next to text or a label. */
const PATHS = {
  alert: "M12 3.5 22 20.5H2ZM12 10v5M12 17.5v.5",
  arrowLeft: "M20 12H4M10.5 5.5 4 12l6.5 6.5",
  arrowRight: "M4 12h16M13.5 5.5 20 12l-6.5 6.5",
  boxChecked: "M4 4h16v16H4ZM8 12l3 3 5.5-6",
  boxEmpty: "M4 4h16v16H4Z",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 7.5V12l3 2.5",
  error: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 7.5V13M12 16v.5",
  gauge: "M4 20V13M10 20V9M16 20V5M22 20H2",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c3 3 3.5 6 3.5 9s-.5 6-3.5 9c-3-3-3.5-6-3.5-9S9 6 12 3Z",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z",
  plus: "M12 4v16M4 12h16",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM15.5 15.5 21 21",
  server: "M3 4h18v7H3ZM3 13h18v7H3ZM7 7.5h.5M7 16.5h.5",
  shield: "M12 3 20 6v6c0 4.5-3.5 7.5-8 9-4.5-1.5-8-4.5-8-9V6Z",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M5 5l1.7 1.7M17.3 17.3 19 19M19 5l-1.7 1.7M6.7 17.3 5 19",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn("inline-block size-4 shrink-0", className)}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
