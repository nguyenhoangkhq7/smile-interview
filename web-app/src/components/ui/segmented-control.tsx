import type { ComponentProps } from "react"

import { cn } from "@/lib/utils"

function SegmentedControl({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      role="group"
      data-slot="segmented-control"
      className={cn("inline-flex w-fit flex-wrap items-center gap-0.5 rounded-lg", className)}
      {...props}
    />
  )
}

function SegmentedControlItem({ className, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      aria-pressed={false}
      data-slot="segmented-control-item"
      className={cn(
        "inline-flex min-h-8 items-center justify-center gap-1.5 rounded-md border border-transparent px-2.5 text-sm select-none transition-colors",
        "focus-visible:relative focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        "disabled:pointer-events-none disabled:opacity-50",
        className
      )}
      {...props}
    />
  )
}

export { SegmentedControl, SegmentedControlItem }
