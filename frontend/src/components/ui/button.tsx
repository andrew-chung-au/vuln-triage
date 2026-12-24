import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

// Disabled buttons change colour instead of opacity, which would push the text
// below 4.5:1 contrast.
const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md border-2 cursor-pointer transition-[translate,box-shadow] duration-[80ms] ease-out motion-reduce:transition-none disabled:pointer-events-none disabled:border-dashed disabled:bg-muted disabled:text-muted-foreground disabled:shadow-none",
  {
    variants: {
      variant: {
        default:
          "type-mono bg-accent text-accent-foreground shadow-hard hover:translate-px hover:shadow-hard-hover active:translate-1 active:shadow-none",
        outline: "type-mono-sm bg-card text-foreground hover:bg-muted active:translate-px",
      },
      size: {
        default: "h-10 px-4",
        sm: "h-9 px-3",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
