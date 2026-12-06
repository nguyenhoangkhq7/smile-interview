import type { ComponentProps } from "react"

import { cn } from "@/lib/utils"

function Card({
  className,
  variant = "default",
  ...props
}: ComponentProps<"div"> & { variant?: "default" | "nested" }) {
  return (
    <div
      data-slot="card"
      className={cn(
        "rounded-xl border border-border-subtle text-text-primary shadow-card-nested transition-colors hover:border-border-strong focus-within:border-border-strong",
        variant === "nested" ? "bg-card-nested" : "bg-surface",
        className
      )}
      {...props}
    />
  )
}

export { Card }
