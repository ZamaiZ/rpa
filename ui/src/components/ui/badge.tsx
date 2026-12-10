import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex h-5 w-fit shrink-0 items-center gap-1.5 rounded-md border px-1.5 text-[11px] leading-none font-semibold whitespace-nowrap [&_svg]:size-3',
  {
    variants: {
      tone: {
        neutral: 'border-border bg-muted/70 text-muted-foreground',
        primary: 'border-foreground/15 bg-foreground/8 text-foreground',
        success: 'border-success/25 bg-success-soft text-success-text',
        warning: 'border-warning/30 bg-warning-soft text-warning-text',
        danger: 'border-danger/25 bg-danger-soft text-danger-text',
        info: 'border-info/25 bg-info-soft text-info-text',
        uncertain: 'border-dashed border-uncertain/50 bg-uncertain-soft text-uncertain-text',
      },
    },
    defaultVariants: { tone: 'neutral' },
  },
)

export type Tone = NonNullable<VariantProps<typeof badgeVariants>['tone']>

function Badge({ className, tone, ...props }: React.ComponentProps<'span'> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />
}

export { Badge }
