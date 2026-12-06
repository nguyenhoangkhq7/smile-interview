import type { ComponentProps } from "react"

import { cn } from "@/lib/utils"

function EmptyState({
  className,
  dropActive = false,
  ...props
}: ComponentProps<"div"> & { dropActive?: boolean }) {
  return (
    <div
      data-slot="empty-state"
      data-drop-active={dropActive || undefined}
      className={cn(
        "rounded-lg border border-dashed border-border-dropzone px-3 py-5 text-center text-xs text-text-muted",
        "data-drop-active:border-emerald-soft-border data-drop-active:bg-emerald-soft data-drop-active:text-emerald-soft-text",
        className
      )}
      {...props}
    />
  )
}

export { EmptyState }
