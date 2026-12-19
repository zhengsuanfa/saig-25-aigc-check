import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { apiBlob, type Role } from './api'

// ---------------- toasts ----------------
type ToastKind = 'ok' | 'error' | 'warn'
interface ToastItem { id: number; kind: ToastKind; text: string }
const ToastCtx = createContext<(text: string, kind?: ToastKind) => void>(() => {})

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const push = useCallback((text: string, kind: ToastKind = 'ok') => {
    const id = Date.now() + Math.random()
    setItems((x) => [...x, { id, kind, text }])
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === 'error' ? 9000 : 4500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`} data-testid="toast">
            <span>{t.text}</span>
            <button aria-label="关闭提示" onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}><X size={16} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export const useToast = () => useContext(ToastCtx)

// ---------------- authed image (fetch with bearer token -> blob URL) ----------------
const cache = new Map<string, string>()

export function useAuthedImage(path: string | null | undefined, role?: Role) {
  const [url, setUrl] = useState<string | null>(path ? cache.get(path) || null : null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!path) { setUrl(null); return }
    if (cache.has(path)) { setUrl(cache.get(path)!); return }
    let alive = true
    const rel = path.replace(/^\/api\/v1/, '')
    apiBlob(rel, { role })
      .then(({ blob }) => {
        const u = URL.createObjectURL(blob)
        cache.set(path, u)
        if (alive) setUrl(u)
      })
      .catch((e) => alive && setError(String(e?.message || e)))
    return () => { alive = false }
  }, [path, role])
  return { url, error }
}

export function AuthedImg({ src, alt, className, role, onLoad, imgRef }: { src: string; alt: string; className?: string; role?: Role; onLoad?: () => void; imgRef?: React.Ref<HTMLImageElement> }) {
  const { url, error } = useAuthedImage(src, role)
  if (error) return <div className={className} role="img" aria-label={`${alt}（加载失败）`} style={{ display: 'grid', placeItems: 'center', color: '#b3261e', fontSize: 13 }}>图片加载失败</div>
  if (!url) return <div className={className} role="img" aria-label={`${alt}（加载中）`} />
  return <img ref={imgRef} src={url} alt={alt} className={className} onLoad={onLoad} />
}

// ---------------- polling ----------------
export function usePoll(fn: () => Promise<boolean | void>, intervalMs: number, active: boolean) {
  const ref = useRef(fn)
  ref.current = fn
  useEffect(() => {
    if (!active) return
    let alive = true
    let timer: ReturnType<typeof setTimeout>
    let failures = 0
    const tick = async () => {
      try {
        const stop = await ref.current()
        failures = 0
        if (stop === true || !alive) return
      } catch {
        failures += 1 // back off on errors: 1x, 2x, 4x ... up to 8x
      }
      if (alive) timer = setTimeout(tick, intervalMs * Math.min(8, 2 ** failures))
    }
    timer = setTimeout(tick, intervalMs)
    return () => { alive = false; clearTimeout(timer) }
  }, [active, intervalMs])
}

export function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(2)} MB`
}

export function fmtTime(iso?: string | null) {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('zh-CN', { hour12: false })
}
