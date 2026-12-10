import { useCallback, useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, ExternalLink, ImageIcon, ZoomIn } from '@/lib/icons'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Badge } from '@/components/ui/badge'
import { Segmented } from '@/components/ui/segmented'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { fileUrl, type Capture } from '@/lib/api'
import { EmptyState } from './common'

const KIND = { falha: { label: 'Falha', tone: 'danger' }, acao: { label: 'Ação', tone: 'neutral' }, passo: { label: 'Passo', tone: 'neutral' } } as const

export function Gallery({ captures, columns = 'grid-cols-2 md:grid-cols-3 xl:grid-cols-4' }: { captures: Capture[]; columns?: string }) {
  const [kind, setKind] = useState<'todas' | Capture['tipo']>('todas')
  const [current, setCurrent] = useState<number | null>(null)
  const [zoom, setZoom] = useState(false)
  const items = captures.filter((c) => kind === 'todas' || c.tipo === kind)
  const count = (k: Capture['tipo']) => captures.filter((c) => c.tipo === k).length

  const move = useCallback((delta: number) => {
    setCurrent((i) => (i == null ? i : (i + delta + items.length) % items.length))
    setZoom(false)
  }, [items.length])

  useEffect(() => {
    if (current == null) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') move(1)
      if (e.key === 'ArrowLeft') move(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [current, move])

  if (!captures.length)
    return <EmptyState icon={ImageIcon} title="Nenhuma captura ainda" description="Os prints de cada ação do robô aparecem aqui conforme são salvos." />

  const open = current != null ? items[current] : null

  return (
    <div className="space-y-4">
      <Segmented
        value={kind}
        onChange={setKind}
        size="sm"
        label="Filtrar capturas"
        options={(['todas', 'falha', 'acao', 'passo'] as const).map((k) => ({ value: k, label: k === 'todas' ? 'Todas' : KIND[k].label, count: k === 'todas' ? captures.length : count(k) }))}
      />
      <div className={cn('grid gap-3', columns)}>
        {items.map((capture, index) => (
          <button
            key={capture.caminho}
            type="button"
            onClick={() => setCurrent(index)}
            className="group surface-read relative cursor-zoom-in overflow-hidden rounded-xl text-left transition-all outline-none hover:border-foreground/30 hover:shadow-floating focus-visible:ring-[3px] focus-visible:ring-ring/35"
          >
            <div className="aspect-video overflow-hidden border-b bg-muted">
              <img src={fileUrl(capture.caminho)} alt={capture.nome} loading="lazy" className="size-full object-cover object-top transition-transform duration-300 group-hover:scale-[1.03]" />
            </div>
            <div className="flex items-center justify-between gap-2 px-3 py-2">
              <span className="num truncate text-[11.5px] text-muted-foreground">{capture.nome}</span>
              <Badge tone={KIND[capture.tipo].tone}>{KIND[capture.tipo].label}</Badge>
            </div>
            <ZoomIn className="absolute top-2 right-2 size-5 rounded-md bg-black/55 p-1 text-white backdrop-blur-sm opacity-0 transition-opacity group-hover:opacity-100" />
          </button>
        ))}
      </div>

      <Dialog open={open != null} onOpenChange={(o) => !o && setCurrent(null)}>
        <DialogContent className="max-w-[min(1200px,calc(100%-2rem))] gap-3 p-4 sm:max-w-[min(1200px,calc(100%-2rem))]">
          {open && (
            <>
              <div className="flex items-center justify-between gap-3 pr-8">
                <div className="min-w-0">
                  <DialogTitle className="truncate font-mono text-sm">{open.nome}</DialogTitle>
                  <DialogDescription>{(current ?? 0) + 1} de {items.length} · use ← → para navegar</DialogDescription>
                </div>
                <div className="flex gap-1.5">
                  <Button variant="outline" size="icon-sm" onClick={() => move(-1)} aria-label="Anterior"><ChevronLeft /></Button>
                  <Button variant="outline" size="icon-sm" onClick={() => move(1)} aria-label="Próxima"><ChevronRight /></Button>
                  <Button variant="outline" size="icon-sm" asChild aria-label="Abrir em nova aba">
                    <a href={fileUrl(open.caminho)} target="_blank" rel="noreferrer"><ExternalLink /></a>
                  </Button>
                </div>
              </div>
              <div className={cn('overflow-auto rounded-lg border bg-black/40', zoom ? 'max-h-[75vh] cursor-zoom-out' : 'cursor-zoom-in')} onClick={() => setZoom((z) => !z)}>
                <img src={fileUrl(open.caminho)} alt={open.nome} className={cn('mx-auto block', zoom ? 'max-w-none' : 'max-h-[75vh] w-auto max-w-full')} />
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
