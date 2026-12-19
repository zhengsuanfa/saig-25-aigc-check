import { useCallback, useEffect, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ZoomIn, Maximize, Image as ImageIcon, Lock, Tag, ScanText, MapPin, Eye, CheckCircle2, XCircle, HelpCircle, RotateCcw, Gauge, PenLine } from 'lucide-react'
import { api, errText, type BBox, type Candidate, type Work } from '../api'
import { AuthedImg, fmtTime, usePoll, useToast } from '../hooks'
import { FootNote, PageHeader } from '../components/Shell'
import { ExplicitStatus, ImplicitStatus } from '../components/Status'
import { AssistPanel, SecondOpinionPanel } from '../components/Saig'
import { Fx } from '../components/Fx'

function locationOf(b: BBox) {
  const cx = b.x + b.w / 2, cy = b.y + b.h / 2
  const h = cx < 0.4 ? '左' : cx > 0.6 ? '右' : '中'
  const v = cy < 0.4 ? '上' : cy > 0.6 ? '下' : '中'
  if (h === '中' && v === '中') return '中央'
  if (h === '中') return `${v}中`
  if (v === '中') return `${h}中`
  return `${h}${v}`
}

export default function LocatePage() {
  const { id } = useParams()
  const nav = useNavigate()
  const toast = useToast()
  const [work, setWork] = useState<Work | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [sel, setSel] = useState<number>(0)
  const [drawn, setDrawn] = useState<BBox | null>(null)
  const [drawing, setDrawing] = useState<{ x0: number; y0: number } | null>(null)
  const [drawMode, setDrawMode] = useState(false)
  const [zoom, setZoom] = useState(1)
  const [reviewer, setReviewer] = useState(localStorage.getItem('yinhe.reviewer') || '')
  const [note, setNote] = useState('')
  const [text, setText] = useState('')
  const [saving, setSaving] = useState(false)
  const imgRef = useRef<HTMLImageElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [imgReady, setImgReady] = useState(0)
  // a short sweep after the image appears and after a different region is selected (decorative only)
  const [sweep, setSweep] = useState(false)
  const pulse = useCallback(() => { setSweep(true); window.setTimeout(() => setSweep(false), 1400) }, [])
  const [zoomSweep, setZoomSweep] = useState(false)
  useEffect(() => { setZoomSweep(true); const t = window.setTimeout(() => setZoomSweep(false), 900); return () => window.clearTimeout(t) }, [sel, drawn])

  const load = useCallback(async () => {
    try {
      const w = await api<Work>(`/works/${id}`)
      setWork(w)
      setErr(null)
      return w
    } catch (e) {
      setErr(errText(e))
      throw e
    }
  }, [id])
  useEffect(() => { load().catch(() => {}) }, [load])
  usePoll(async () => {
    const w = await load()
    return !['queued', 'processing'].includes(w.explicitStatus)
  }, 1200, !!work && ['queued', 'processing'].includes(work.explicitStatus))

  const cands: Candidate[] = work?.detection?.candidates || []
  const current: BBox | null = drawn || (cands[sel] ? cands[sel].bbox : work?.review?.bbox || null)

  // 400% local zoom of the selected region, drawn from the real decoded pixels
  useEffect(() => {
    const img = imgRef.current, cv = canvasRef.current
    if (!img || !cv || !img.naturalWidth) return
    const W = img.naturalWidth, H = img.naturalHeight
    const b = current || { x: 0, y: 0, w: 1, h: 1 }
    const pad = 0.6
    const sx = Math.max(0, (b.x - b.w * pad) * W), sy = Math.max(0, (b.y - b.h * pad * 2) * H)
    const sw = Math.min(W - sx, b.w * (1 + 2 * pad) * W), sh = Math.min(H - sy, b.h * (1 + 4 * pad) * H)
    cv.width = Math.max(1, Math.round(sw * 4))
    cv.height = Math.max(1, Math.round(sh * 4))
    const ctx = cv.getContext('2d')!
    ctx.imageSmoothingEnabled = false
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, cv.width, cv.height)
  }, [current, imgReady])

  const rel = (e: RPointerEvent) => {
    const r = imgRef.current!.getBoundingClientRect()
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }
  }
  const onDown = (e: RPointerEvent) => {
    if (!drawMode || !imgRef.current) return
    const p = rel(e)
    setDrawing({ x0: p.x, y0: p.y })
    setDrawn({ x: p.x, y: p.y, w: 0.001, h: 0.001 })
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
  }
  const onMove = (e: RPointerEvent) => {
    if (!drawing) return
    const p = rel(e)
    setDrawn({ x: Math.min(drawing.x0, p.x), y: Math.min(drawing.y0, p.y), w: Math.max(0.002, Math.abs(p.x - drawing.x0)), h: Math.max(0.002, Math.abs(p.y - drawing.y0)) })
  }
  const onUp = () => { if (drawing) { setDrawing(null); setDrawMode(false) } }

  const submit = async (decision: 'present' | 'absent' | 'uncertain') => {
    if (!work) return
    if (!reviewer.trim()) { toast('请填写复核人', 'warn'); return }
    localStorage.setItem('yinhe.reviewer', reviewer.trim())
    const bbox = decision === 'present' ? (drawn || cands[sel]?.bbox || null) : null
    if (decision === 'present' && !bbox) { toast('确认“有标识”需要选中识别框或在图上画框', 'warn'); return }
    setSaving(true)
    try {
      await api('/reviews', { body: { workId: work.id, detectionId: work.detection?.id || null, decision, bbox, text: (text || (drawn ? '' : cands[sel]?.text) || null), reviewer: reviewer.trim(), note: note || null } })
      toast(decision === 'present' ? '已确认：有显式标识' : decision === 'absent' ? '已确认：无显式标识' : '已标记为存疑，保留待复核')
      nav('/')
    } catch (e) {
      toast(errText(e), 'error')
    } finally {
      setSaving(false)
    }
  }

  const redetect = async () => {
    try { await api('/detections', { body: { workId: id } }); toast('已重新排队检测'); await load() } catch (e) { toast(errText(e), 'error') }
  }

  if (err && !work) return <><PageHeader title="显式标识定位" /><div className="alert error" role="alert"><span className="grow">{err}</span><button className="btn sm" onClick={() => load().catch(() => {})}>重试</button><Link className="btn sm" to="/">返回列表</Link></div></>
  if (!work) return <><PageHeader title="显式标识定位" /><div className="empty" aria-busy="true">加载中…</div></>
  const c = cands[sel]
  const det = work.detection

  return (
    <>
      <PageHeader title="显式标识定位" crumb={<span>{work.code}</span>} actions={<Link className="btn big" to="/"><ArrowLeft size={26} aria-hidden /> 返回列表</Link>} />
      <section className="card">
        <div className="split">
          <div>
            <div className="row" style={{ marginBottom: 14 }}>
              <ImageIcon size={30} aria-hidden color="var(--green-900)" />
              <strong style={{ fontSize: 26 }}>{work.originalName}</strong>
              <span className="muted" style={{ fontSize: 20, borderLeft: '1px solid var(--line)', paddingLeft: 16 }}>{work.code}</span>
              <span className="grow" />
              <button className={`icon-btn ${drawMode ? 'on' : ''}`} aria-pressed={drawMode} title="在图上画框纠正" aria-label="在图上画框纠正" onClick={() => setDrawMode((d) => !d)} style={drawMode ? { background: 'var(--mint-150)' } : undefined}><PenLine size={22} /></button>
              <button className="icon-btn" title="放大" aria-label="放大或还原" onClick={() => setZoom((z) => (z >= 2 ? 1 : z + 0.5))}><ZoomIn size={24} /></button>
              <button className="icon-btn" title="全屏" aria-label="全屏查看" onClick={() => wrapRef.current?.requestFullscreen?.()}><Maximize size={22} /></button>
            </div>
            <div style={{ overflow: 'auto', borderRadius: 16, maxHeight: '70vh' }}>
              <div ref={wrapRef} className="viewer-wrap" style={{ width: `${zoom * 100}%`, cursor: drawMode ? 'crosshair' : 'default', touchAction: drawMode ? 'none' : 'auto' }}
                onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} data-testid="viewer">
                <AuthedImg imgRef={imgRef} src={work.fileUrl} alt={`${work.originalName} 原图`} onLoad={() => { setImgReady((n) => n + 1); pulse() }} />
                <Fx variant="scan" active={sweep || ['queued', 'processing'].includes(work.explicitStatus)} />
                {cands.map((cd, i) => (
                  <button key={i} className={`bbox ${cd.kind === 'weak' ? 'weak' : ''} ${i === sel && !drawn ? 'selected' : ''}`} data-testid="bbox"
                    aria-label={`识别框 ${i + 1}：${cd.text}，${cd.location}，置信度 ${(cd.confidence * 100).toFixed(0)}%`}
                    style={{ left: `${cd.bbox.x * 100}%`, top: `${cd.bbox.y * 100}%`, width: `${cd.bbox.w * 100}%`, height: `${cd.bbox.h * 100}%` }}
                    onClick={(e) => { e.stopPropagation(); setSel(i); setDrawn(null) }} />
                ))}
                {work.review?.bbox && !drawn && cands.length === 0 && (
                  <div className="bbox review" style={{ left: `${work.review.bbox.x * 100}%`, top: `${work.review.bbox.y * 100}%`, width: `${work.review.bbox.w * 100}%`, height: `${work.review.bbox.h * 100}%` }} />
                )}
                {drawn && <div className="bbox drawing" data-testid="drawn-box" style={{ left: `${drawn.x * 100}%`, top: `${drawn.y * 100}%`, width: `${drawn.w * 100}%`, height: `${drawn.h * 100}%` }} />}
              </div>
            </div>
            <div className="row" style={{ marginTop: 14, fontSize: 18, color: 'var(--ink-2)' }}>
              <Lock size={22} aria-hidden /> 原图只读 <span className="hash">SHA-256 {work.sha256}</span>
            </div>
            {drawMode && <div className="alert info" style={{ marginTop: 10 }}>按住鼠标（或手指）在图上拖出标识所在区域，松开后可按所画框确认。</div>}
          </div>
          <aside className="col" aria-label="识别详情">
            <div className="row" style={{ fontSize: 22, fontWeight: 700 }}><ZoomIn size={26} aria-hidden /> 局部放大 400%</div>
            <div className="zoom-box"><canvas ref={canvasRef} aria-label="所选区域 4 倍放大" role="img" /><Fx variant="scan" active={zoomSweep} className="fx-zoom" /></div>
            <div>
              <div className="kv"><Tag size={24} aria-hidden /><span className="k">显式标识</span><span><ExplicitStatus status={work.explicitStatus} /></span></div>
              <div className="kv"><ScanText size={24} aria-hidden /><span className="k">识别文本</span><span data-testid="ocr-text">{drawn ? (text || '（人工画框）') : c ? c.text : '—'}</span></div>
              <div className="kv"><MapPin size={24} aria-hidden /><span className="k">位置</span><span data-testid="location">{current ? locationOf(current) : '—'}</span></div>
              <div className="kv"><Gauge size={24} aria-hidden /><span className="k">置信度</span><span>{c && !drawn ? `${(c.confidence * 100).toFixed(1)}%（OCR ${(c.ocr_conf * 100).toFixed(0)}%${c.kind === 'weak' ? '，易混淆措辞' : ''}）` : '—'}</span></div>
              <div className="kv"><Eye size={24} aria-hidden /><span className="k">隐式标识</span><span><ImplicitStatus work={work} /></span></div>
            </div>
            {det && <div className="muted" style={{ fontSize: 14 }}>{det.reason}。引擎 {det.engineVersion}，{det.passes.length} 轮 OCR，{det.elapsedMs} ms，{fmtTime(det.createdAt)}</div>}
            {work.review && <div className="alert info">最近复核：{work.review.decision === 'present' ? '有标识' : work.review.decision === 'absent' ? '无标识' : '存疑'} · {work.review.reviewer} · {fmtTime(work.review.createdAt)}</div>}
            {cands.length > 1 && (
              <div className="row" role="group" aria-label="候选识别框">
                {cands.map((cd, i) => <button key={i} className={`btn sm ${i === sel && !drawn ? 'primary' : ''}`} onClick={() => { setSel(i); setDrawn(null) }}>{i + 1}. {cd.text}</button>)}
              </div>
            )}
            <label className="field-label">复核人<input className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="填写姓名" maxLength={40} /></label>
            {drawn && <label className="field-label">标识文字（人工）<input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="如：AI生成" maxLength={200} /></label>}
            <label className="field-label">备注<input className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} /></label>
            {['queued', 'processing'].includes(work.explicitStatus) ? (
              <div className="alert info">检测进行中…</div>
            ) : (
              <>
                <button className="btn big primary wide" disabled={saving || (!c && !drawn)} onClick={() => submit('present')} data-testid="confirm-present">
                  <CheckCircle2 size={28} aria-hidden /> {drawn ? '按所画框确认有标识' : '确认复核（有标识）'}
                </button>
                <div className="row">
                  <button className="btn grow" disabled={saving} onClick={() => submit('absent')} data-testid="confirm-absent"><XCircle size={20} /> 确认无标识</button>
                  <button className="btn grow" disabled={saving} onClick={() => submit('uncertain')}><HelpCircle size={20} /> 存疑</button>
                </div>
                <button className="btn sm ghost" onClick={redetect}><RotateCcw size={16} /> 重新检测</button>
              </>
            )}
          </aside>
        </div>
        {det && !['queued', 'processing'].includes(work.explicitStatus) && (
          <div className="grid-2 saig-grid">
            <SecondOpinionPanel workId={work.id} workName={work.originalName} />
            <AssistPanel workId={work.id} kind="review_note" title="复核说明（SAIG 文本模型）" what="本作品的本地识别片段文字、位置、置信度与检测状态（不含图片和文件名）" />
          </div>
        )}
        {det?.lines && det.lines.length > 0 && (
          <details style={{ marginTop: 16 }}>
            <summary>全部 OCR 文本行（{det.lines.length}）与检测轮次</summary>
            <table className="data-table" style={{ marginTop: 8 }}>
              <thead><tr><th>文本</th><th>OCR 置信度</th><th>轮次</th><th>归一化坐标 x,y,w,h</th></tr></thead>
              <tbody>{det.lines.map((l, i) => <tr key={i}><td>{l.text}</td><td>{(l.conf * 100).toFixed(1)}%</td><td>{l.pass}</td><td className="mono">{[l.bbox.x, l.bbox.y, l.bbox.w, l.bbox.h].map((v) => v.toFixed(3)).join(', ')}</td></tr>)}</tbody>
            </table>
          </details>
        )}
        <FootNote />
      </section>
    </>
  )
}
