import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-full border px-2 py-0.5 font-label text-micro font-bold uppercase tracking-wide",
  {
    variants: {
      variant: {
        default: "border-outline-variant bg-surface-container text-on-surface-variant",
        urgent: "border-error/20 bg-error-container text-triage-urgent",
        "needs-reply": "border-secondary/20 bg-surface-container-highest text-secondary",
        informational: "border-outline-variant bg-surface-container-highest text-primary",
        promotional: "border-outline-variant bg-surface-container text-triage-promotional",
        processing: "border-outline-variant bg-surface-container text-status-processing",
        failed: "border-error/20 bg-error-container text-status-failed",
        ready: "border-outline-variant bg-surface-container-high text-status-ready",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export function Badge({
  className,
  variant,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
