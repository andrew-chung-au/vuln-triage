import { cn } from "@/lib/utils";
import { ThemeToggle } from "./ThemeToggle";

/**
 * The artwork of frontend/design/Brand-Logo-Mark.svg. It is inline so that "P1"
 * uses the page's font and the outline can be light in dark mode; the mark is
 * black and would disappear on a dark card.
 */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 200 200" fill="none" className={cn("shrink-0", className)}>
      <polygon points="100,16 176,58 176,142 100,184 24,142 24,58" fill="#111111" stroke="var(--logo-outline)" strokeWidth="14" strokeLinejoin="round" />
      <polygon points="100,22 168,60 100,98 32,60" fill="#FFD500" stroke="#111111" strokeWidth="6" strokeLinejoin="round" />
      <text x="100" y="72" textAnchor="middle" fontFamily="var(--font-mono)" fontWeight="800" fontSize="38" fill="#111111">P1</text>
      <polygon points="100,100 170,62 170,140 100,178" fill="#262626" />
      <line x1="100" y1="100" x2="100" y2="178" stroke="#F4F1EA" strokeWidth="5" />
    </svg>
  );
}

const SIZES = {
  sm: { mark: "size-8 lg:size-9", text: "text-[13px] lg:text-[15px]", half: "px-1" },
  lg: { mark: "size-12 lg:size-16", text: "text-[22px] lg:text-[28px]", half: "px-1.5 py-0.5" },
};

/** The logo: announced once, as "VulnTriage". */
export function Brand({ size = "sm" }: { size?: keyof typeof SIZES }) {
  const s = SIZES[size];
  return (
    <span role="img" aria-label="VulnTriage" className={cn("inline-flex shrink-0 items-center", size === "lg" ? "gap-3" : "gap-2")}>
      <LogoMark className={s.mark} />
      <span aria-hidden="true" className={cn("flex flex-col font-mono font-extrabold", s.text, "leading-none")}>
        <span className="wordmark-outline">Vuln</span>
        <span className={cn("w-fit rounded-sm bg-accent leading-tight text-accent-foreground", s.half)}>Triage</span>
      </span>
    </span>
  );
}

const CUBES = [
  { y: 240, label: "P4", ink: "#111111", left: "#9E9B93", top: "#B8B5AD", right: "#7D7A72" },
  { y: 146, label: "P2", ink: "#111111", left: "#F26B21", top: "#FF8A47", right: "#CC5210" },
  { y: 52, label: "P1", ink: "#FFFFFF", left: "#D7263D", top: "#F03E56", right: "#A8182B" },
];

/** The login page's stack of ranked package cubes, from the login mockup. */
export function PackageCubes({ className }: { className?: string }) {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 360 396" className={className}>
      {CUBES.map((c) => (
        <g key={c.label} transform={`translate(90, ${c.y})`}>
          <polygon points="90,0 170,44 170,104 90,148 10,104 10,44" fill={c.left} stroke="#111111" strokeWidth="4" strokeLinejoin="round" />
          <polygon points="90,4 166,46 90,88 14,46" fill={c.top} />
          <polygon points="90,88 166,46 166,102 90,144" fill={c.right} />
          <text x="90" y={c.label === "P1" ? 58 : 73} textAnchor="middle" fontFamily="var(--font-mono)" fontWeight="800" fontSize={c.label === "P1" ? 26 : 22} fill={c.ink}>{c.label}</text>
        </g>
      ))}
    </svg>
  );
}

/** The page frame for screens outside the signed-in layout: not found and error. */
export function PublicPage({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col gap-6 p-4 lg:p-8">
      <header className="flex items-center justify-between">
        <Brand />
        <ThemeToggle className="shadow-hard" />
      </header>
      <main className="flex flex-1 items-center justify-center">
        <div className="w-full max-w-md rounded-md border-2 bg-card p-6 text-center shadow-hard lg:p-8">{children}</div>
      </main>
    </div>
  );
}
