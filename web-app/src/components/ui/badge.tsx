import { mergeProps } from "@base-ui/react/merge-props"
import { useRender } from "@base-ui/react/use-render"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const badgeVariants = cva(
  "group/badge inline-flex h-5 w-fit shrink-0 items-center justify-center gap-1 overflow-hidden rounded-4xl border border-transparent px-2 py-0.5 text-xs font-medium whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50 has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 aria-invalid:border-destructive [&>svg]:pointer-events-none [&>svg]:size-3!",
  {
    variants: {
      variant: {
        default: "border-emerald-soft-border bg-emerald-soft text-emerald-soft-text [&:is(a,button)]:hover:bg-emerald-soft/80 [&:is(a,button)]:active:bg-emerald-soft/60",
        secondary:
          "border-border-subtle bg-recessed text-text-secondary [&:is(a,button)]:hover:bg-control-hover [&:is(a,button)]:active:border-border-strong",
        destructive:
          "bg-destructive-soft text-destructive [&:is(a,button)]:hover:bg-destructive/20 [&:is(a,button)]:active:bg-destructive/30",
        outline:
          "border-border-subtle text-text-primary [&:is(a,button)]:hover:bg-control-hover [&:is(a,button)]:active:bg-recessed",
        ghost:
          "text-text-secondary [&:is(a,button)]:hover:bg-control-hover [&:is(a,button)]:hover:text-text-primary [&:is(a,button)]:active:bg-recessed",
        link: "text-emerald-text underline-offset-4 [&:is(a,button)]:hover:underline [&:is(a,button)]:active:underline [&:is(a,button)]:active:decoration-2",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

function Badge({
  className,
  variant = "default",
  render,
  ...props
}: useRender.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return useRender({
    defaultTagName: "span",
    props: mergeProps<"span">(
      {
        className: cn(badgeVariants({ variant }), className),
      },
      props
    ),
    render,
    state: {
      slot: "badge",
      variant,
    },
  })
}

export { Badge, badgeVariants }
