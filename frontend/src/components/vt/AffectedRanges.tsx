import type { AffectedRange } from "@/services/types";

export function AffectedRanges({ ranges }: { ranges: AffectedRange[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {ranges.map((r, i) => (
        <li key={i} data-testid="affected-range" className="flex flex-col gap-0.5">
          <span className="type-mono">{r.range}</span>
          {r.fixedVersion ? (
            <span className="type-mono-sm text-muted-foreground">
              fixed in <span className="font-bold text-foreground">{r.fixedVersion}</span>
            </span>
          ) : (
            <span className="type-mono-sm text-danger">no fixed version</span>
          )}
        </li>
      ))}
    </ul>
  );
}
