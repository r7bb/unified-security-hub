import * as React from "react";

import { cn } from "@/lib/utils";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        "h-10 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink transition-colors placeholder:text-muted/70 hover:border-[#B5C4CA] focus-visible:border-tide focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tide/25 file:mr-3 file:rounded-md file:border-0 file:bg-tide-tint file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-tide",
        className,
      )}
      {...props}
    />
  ),
);
Input.displayName = "Input";
