import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { ServiceError } from "@/services";
import { Icon, type IconName } from "./Icons";

export const errorMessage = (error: unknown) =>
  error instanceof ServiceError ? error.message : "Something went wrong.";

/** A failed request. The only kind of alert in the app besides form errors. */
export function ErrorPanel({
  title,
  error,
  onRetry,
  children,
}: {
  title?: string;
  error: unknown;
  onRetry?: (() => void) | undefined;
  children?: React.ReactNode;
}) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-md border-2 bg-card p-4 shadow-hard">
      <Icon name="error" className="size-5 self-start text-danger" />
      <div className="min-w-0 flex-1 basis-48 space-y-1">
        {title && <p className="type-mono">{title}</p>}
        <p className="type-small text-muted-foreground">{errorMessage(error)}</p>
      </div>
      {onRetry && <Button variant="outline" size="sm" onClick={onRetry}>Try again</Button>}
      {children}
    </div>
  );
}

/** A standing amber notice. It is information, not an error, so it is not an alert. */
export function Banner({
  icon = "alert",
  className,
  textClassName = "type-mono-sm",
  children,
}: {
  icon?: IconName;
  className?: string;
  textClassName?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("flex items-start gap-2 rounded-md border-2 border-ink bg-notice p-3 text-notice-foreground", className)}>
      <Icon name={icon} className="size-[18px]" />
      <p className={cn("min-w-0", textClassName)}>{children}</p>
    </div>
  );
}

export function EmptyState({ image, title, text, children }: { image: string; title: string; text: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border-2 bg-card p-6 text-center shadow-hard">
      <img src={image} alt="" className="h-24 w-36 object-contain" />
      <h2 className="type-h2">{title}</h2>
      <p className="type-small text-muted-foreground">{text}</p>
      {children}
    </div>
  );
}

/** Placeholder rows. The page's status line says that it is loading. */
export function Skeleton({ rows = 4 }: { rows?: number }) {
  const bar = "h-6 animate-pulse rounded-sm border border-border-muted bg-muted motion-reduce:animate-none";
  return (
    <div aria-hidden="true" data-testid="skeleton" className="flex flex-col gap-3 rounded-md border-2 bg-card p-4 shadow-hard">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="grid grid-cols-[2fr_3fr] gap-3 lg:grid-cols-5">
          <div className={bar} />
          <div className={bar} />
          <div className={cn(bar, "hidden lg:col-span-2 lg:block")} />
          <div className={cn(bar, "hidden lg:block")} />
        </div>
      ))}
    </div>
  );
}

/** What screen readers hear when a page loads or its list changes. Keep it mounted; change the text. */
export function LiveStatus({ children }: { children: React.ReactNode }) {
  return <p role="status" className="sr-only">{children}</p>;
}
