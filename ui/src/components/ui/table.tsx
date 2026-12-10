import * as React from 'react'
import { cn } from '@/lib/utils'

function Table({ className, ...props }: React.ComponentProps<'table'>) {
  return <table className={cn('w-full text-[13px]', className)} {...props} />
}
function THead({ className, ...props }: React.ComponentProps<'thead'>) {
  return <thead className={cn('border-b text-left', className)} {...props} />
}
function TH({ className, ...props }: React.ComponentProps<'th'>) {
  return <th className={cn('h-10 px-3 text-[11px] font-semibold tracking-[0.08em] whitespace-nowrap text-muted-foreground uppercase', className)} {...props} />
}
function TR({ className, ...props }: React.ComponentProps<'tr'>) {
  return <tr className={cn('border-b border-border/70 transition-colors last:border-0 hover:bg-accent/40', className)} {...props} />
}
function TD({ className, ...props }: React.ComponentProps<'td'>) {
  return <td className={cn('px-3 py-3 align-middle', className)} {...props} />
}

export { Table, THead, TH, TR, TD }
