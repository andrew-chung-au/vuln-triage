import { STATUS_LABEL, type AuditEntry, type FindingStatus } from "@/services";
import { formatDate } from "./Badges";
import { Icon } from "./Icons";

const isStatus = (value: string): value is FindingStatus => value in STATUS_LABEL;

/** Stored audit values are wire values; the screen shows the human label. */
export function formatAuditValue(field: string, value: string | null): string {
  if (value === null) return "—";
  return field === "status" && isStatus(value) ? STATUS_LABEL[value] : value;
}

/**
 * A table drawn as a timeline. The CSS changes the display of the table
 * elements, which makes browsers drop their table meaning, so each has its role
 * written out. The visible "Previous:" labels repeat the column headers, so
 * screen readers skip them.
 */
export function AuditTrail({ entries }: { entries: AuditEntry[] }) {
  if (entries.length === 0) return <p className="type-small text-muted-foreground">No changes recorded.</p>;

  return (
    <table role="table" aria-label="Audit trail" className="ml-1.5 block border-l-2 pl-4">
      <thead role="rowgroup" className="sr-only">
        <tr role="row">
          {["Who", "When", "Previous", "New", "Reason"].map((h) => (
            <th key={h} role="columnheader" scope="col">{h}</th>
          ))}
        </tr>
      </thead>
      <tbody role="rowgroup" className="flex flex-col gap-4">
        {entries.map((a) => (
          <tr key={a.id} role="row" className="type-small flex flex-wrap items-baseline gap-x-2 gap-y-1 text-muted-foreground">
            <td role="cell" className="type-mono relative min-w-0 basis-full text-foreground sm:basis-[calc(100%-11.5rem)]">
              <span aria-hidden="true" className="absolute top-1 -left-[23px] size-3 rounded-sm border-2 border-ink bg-accent" />
              {a.actorDisplayName ?? a.actor}
            </td>
            <td role="cell" className="type-mono-sm basis-full tabular-nums sm:basis-44 sm:text-right">{formatDate(a.createdAt)}</td>
            <td role="cell">
              <span aria-hidden="true">Previous: </span>
              <span className="font-mono">{formatAuditValue(a.field, a.previousValue)}</span>
            </td>
            <td role="cell">
              <Icon name="arrowRight" className="mr-1 size-3 align-[-1px]" />
              <span aria-hidden="true">New: </span>
              <span className="font-mono font-semibold text-foreground">{formatAuditValue(a.field, a.newValue)}</span>
            </td>
            <td role="cell" className="min-w-0">
              <span aria-hidden="true">· Reason: </span>
              <span>{a.reason ?? "—"}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
