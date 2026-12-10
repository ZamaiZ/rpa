import { cn } from '@/lib/utils'

function Skeleton({ className, ...props }: React.ComponentProps<'div'>) {
  return (
    <div
      className={cn('animate-shimmer rounded-md bg-[linear-gradient(110deg,var(--muted)_30%,color-mix(in_oklab,var(--muted)_55%,var(--foreground)_10%)_50%,var(--muted)_70%)] bg-[length:200%_100%]', className)}
      {...props}
    />
  )
}

export { Skeleton }
