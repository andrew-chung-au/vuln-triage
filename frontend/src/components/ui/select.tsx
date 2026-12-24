import * as React from "react";

import { cn } from "@/lib/utils";

/** The browser's own select list, so it keeps native keyboard and mobile behaviour. */
export function Select({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <select
      className={cn("type-mono-sm h-10 w-full min-w-0 cursor-pointer rounded-md border-2 bg-card px-3 text-foreground", className)}
      {...props}
    />
  );
}
