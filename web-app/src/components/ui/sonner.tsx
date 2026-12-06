"use client"

import { useTheme } from "next-themes"
import { Toaster as Sonner, type ToasterProps } from "sonner"
import { CircleCheckIcon, InfoIcon, TriangleAlertIcon, OctagonXIcon, Loader2Icon } from "lucide-react"

const Toaster = ({ ...props }: ToasterProps) => {
  const { theme = "system" } = useTheme()

  return (
    <Sonner
      theme={theme as ToasterProps["theme"]}
      className="toaster group"
      icons={{
        success: (
          <CircleCheckIcon className="size-4" />
        ),
        info: (
          <InfoIcon className="size-4" />
        ),
        warning: (
          <TriangleAlertIcon className="size-4" />
        ),
        error: (
          <OctagonXIcon className="size-4" />
        ),
        loading: (
          <Loader2Icon className="size-4 animate-spin" />
        ),
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
          "--border-radius": "var(--radius)",
          "--success-bg": "var(--brand-emerald-soft-bg)",
          "--success-border": "var(--brand-emerald-soft-border)",
          "--success-text": "var(--brand-emerald-soft-text)",
          "--info-bg": "color-mix(in srgb, var(--status-info-text) 10%, var(--popover))",
          "--info-border": "color-mix(in srgb, var(--status-info-text) 30%, var(--popover))",
          "--info-text": "var(--status-info-text)",
          "--warning-bg": "var(--brand-orange-soft-bg)",
          "--warning-border": "var(--brand-orange-soft-border)",
          "--warning-text": "var(--brand-orange-soft-text)",
          "--error-bg": "var(--destructive-soft-bg)",
          "--error-border": "color-mix(in srgb, var(--destructive) 30%, var(--popover))",
          "--error-text": "var(--destructive)",
        } as React.CSSProperties
      }
      toastOptions={{
        classNames: {
          toast: "cn-toast",
        },
      }}
      {...props}
    />
  )
}

export { Toaster }
