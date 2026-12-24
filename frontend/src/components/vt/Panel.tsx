import { cn } from "@/lib/utils";

/** A titled card, the building block of the detail page. */
export function Panel({ title, className, children }: { title: string; className?: string; children: React.ReactNode }) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-3 rounded-md border-2 bg-card p-4 shadow-hard lg:gap-4 lg:p-6", className)}>
      <h2 className="type-h2">{title}</h2>
      {children}
    </section>
  );
}
