import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Image as ImageIcon, Lock, Copy, ZoomIn, ZoomOut, Minus, Plus, Maximize2, Scan, Hand, AlertTriangle, Loader2 } from 'lucide-react'
import { api, apiBlob, errText, ApiError, type Artifact, type Work } from '../api'
import { AuthedImg, useToast } from '../hooks'
import { FootNote, PageHeader } from '../components/Shell'
import { ExplicitStatus, ImplicitStatus } from '../components/Status'

const POSITIONS = ['右下', '左下', '右上', '左上', '下中', '上中']

export default function LabelPage() {
  const { id } = useParams()
  const nav = useNavigate()
  const toast = useToast()
  const [work, setWork] = useState<Work | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [view, setView] = useState<'orig' | 'copy'>('copy')
  const [text, setText] = useState('AI生成')
  const [position, setPosition] = useState('右下')
  const [margin, setMargin] = useState(32)
  const [ratio, setRatio] = useState(6)
  const [style, setStyle] = useState<'auto' | 'dark' | 'light'>('auto')
  const [opacity, setOpacity] = useState(85)
  const [copyName, setCopyName] = useState('')
  const [rights, setRights] = useState(false)
  const [basis, setBasis] = useState('')
  const [operator, setOperator] = useState(localStorage.getItem('yinhe.reviewer') || '')
  const [preview, setPreview] = useState<string | null>(null)
  const [geo, setGeo] = useState<Record<string, any> | null>(null)
  const [previewErr, setPreviewErr] = useState<ApiError | null>(null)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [saving, setSaving] = useState(false)
  const [scale, setScale] = useState(100)
  const [fit, setFit] = useState(true)
  const idem = useRef('')

  const load = useCallback(async () => {
    try {
      const w = await api<Work>(`/works/${id}`)
      setWork(w)
      setCopyName((n) => n || `${w.originalName.replace(/\.[^.]+$/, '')}_标识`)
      setErr(null)
    } catch (e) { setErr(errText(e)) }
  }, [id])
  useEffect(() => { load() }, [load])

  const body = () => ({ workId: id, text, position, marginPx: margin, heightRatio: ratio / 100, style, plateOpacity: opacity / 100, copyName,
    rightsConfirmed: rights, authorizationBasis: basis, operator })

  // live preview (debounced, cancellable)
  useEffect(() => {
    if (!work) return
    const ctrl = new AbortController()
    const t = setTimeout(async () => {
      setLoadingPreview(true)
      try {
        const r = await apiBlob('/authorized-copies/preview', { body: body(), signal: ctrl.signal, timeoutMs: 30_000 })
        setPreview((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(r.blob) })
        const g = r.headers.get('x-label-geometry')
        setGeo(g ? JSON.parse(g) : null)
        setPreviewErr(null)
      } catch (e) {
        if (e instanceof ApiError && e.code !== 'CANCELLED') setPreviewErr(e)
      } finally {
        setLoadingPreview(false)
      }
    }, 350)
    idem.current = ''
    return () => { clearTimeout(t); ctrl.abort() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [work, text, position, margin, ratio, style, opacity])

  const save = async () => {
    if (!rights) { toast('请先勾选“我已获得补标授权”', 'warn'); return }
    if (!basis.trim() || !operator.trim()) { toast('请填写授权依据和操作人', 'warn'); return }
    setSaving(true)
    if (!idem.current) idem.current = crypto.randomUUID()
    try {
      const a = await api<Artifact>('/authorized-copies', { body: body(), headers: { 'Idempotency-Key': idem.current }, timeoutMs: 60_000 })
      localStorage.setItem('yinhe.reviewer', operator)
      toast(`已另存副本 ${a.filename}；原图未改动`)
      nav(`/works/${id}/readback?source=${a.id}`)
    } catch (e) {
      toast(errText(e), 'error')
      if (e instanceof ApiError) setPreviewErr(e)
    } finally { setSaving(false) }
  }

  if (err) return <><PageHeader title="补标预览" /><div className="alert error" role="alert"><span className="grow">{err}</span><button className="btn sm" onClick={load}>重试</button></div></>
  if (!work) return <><PageHeader title="补标预览" /><div className="empty" aria-busy="true">加载中…</div></>
  const blocked = ['detected', 'confirmed_present', 'review', 'queued', 'processing', 'failed'].includes(work.explicitStatus)

  return (
    <>
      <PageHeader title="补标预览" crumb={<span>{work.code}</span>} actions={<Link className="btn big primary" to="/"><ArrowLeft size={26} aria-hidden /> 返回列表</Link>} />
      <div className="split">
        <section className="card">
          <div className="row" style={{ marginBottom: 16 }}>
            <ImageIcon size={30} aria-hidden color="var(--green-900)" />
            <strong style={{ fontSize: 26 }}>{work.originalName}</strong>
            <span className="muted" style={{ fontSize: 20 }}>{work.code}</span>
            <span className="grow" />
            <div className="segmented" role="tablist" aria-label="预览切换">
              <button role="tab" aria-selected={view === 'orig'} className={view === 'orig' ? 'on' : ''} onClick={() => setView('orig')}>原图</button>
              <button role="tab" aria-selected={view === 'copy'} className={view === 'copy' ? 'on' : ''} onClick={() => setView('copy')} data-testid="tab-copy">副本预览</button>
            </div>
          </div>
          <div style={{ overflow: 'auto', maxHeight: '64vh', borderRadius: 16, background: '#f4f7f5' }} data-testid="label-preview">
            <div style={{ width: fit ? '100%' : `${(work.width * scale) / 100}px`, position: 'relative' }}>
              {view === 'orig' ? (
                <AuthedImg src={work.fileUrl} alt="原图" className="" />
              ) : preview ? (
                <img src={preview} alt="补标副本预览" style={{ width: '100%', display: 'block' }} />
              ) : (
                <div className="empty">{loadingPreview ? <Loader2 className="spin" /> : '预览不可用'}</div>
              )}
            </div>
          </div>
          <div className="zoombar" role="toolbar" aria-label="缩放">
            <button aria-label="缩小" onClick={() => { setFit(false); setScale((s) => Math.max(25, s - 25)) }}><ZoomOut size={22} /></button>
            <button aria-label="减" onClick={() => { setFit(false); setScale((s) => Math.max(25, s - 10)) }}><Minus size={20} /></button>
            <span style={{ background: 'var(--mint-50)', borderRadius: 10, padding: '4px 14px' }}>{fit ? '适应' : `${scale}%`}</span>
            <button aria-label="加" onClick={() => { setFit(false); setScale((s) => Math.min(400, s + 10)) }}><Plus size={20} /></button>
            <button aria-label="放大" onClick={() => { setFit(false); setScale((s) => Math.min(400, s + 25)) }}><ZoomIn size={22} /></button>
            <span className="sep" />
            <button onClick={() => setFit(true)}><Scan size={20} /> 适应屏幕</button>
            <span className="sep" />
            <button onClick={() => { setFit(false); setScale(100) }}><Maximize2 size={20} /> 实际大小</button>
            <span className="sep" />
            <span className="row" style={{ gap: 6, color: 'var(--ink-2)' }}><Hand size={20} /> 拖动滚动条平移</span>
          </div>
          {geo && (
            <div className="muted" style={{ marginTop: 10, fontSize: 14 }} data-testid="geometry">
              文字高度 {geo.textHeightPx}px = 最短边的 {(geo.textHeightRatio * 100).toFixed(1)}%（GB 45438-2025 5.2 e 要求 ≥ 5%）· 对比度 {geo.contrastRatio}:1（本工具要求 ≥ 4.5:1）· 样式 {geo.style === 'dark' ? '深色底板' : '浅色底板'}
            </div>
          )}
          <FootNote />
        </section>
        <aside className="card col" aria-label="补标设置">
          <h2 className="section-title">原图检查</h2>
          <div style={{ background: 'var(--mint-50)', borderRadius: 14, padding: '6px 18px' }}>
            <div className="row" style={{ justifyContent: 'space-between', padding: '8px 0' }}><span>显式标识</span><ExplicitStatus status={work.explicitStatus} /></div>
            <div className="row" style={{ justifyContent: 'space-between', padding: '8px 0' }}><span>隐式标识</span><ImplicitStatus work={work} /></div>
          </div>
          {blocked && (
            <div className="alert warn" role="alert" data-testid="conflict">
              <AlertTriangle size={20} />
              <span className="grow">
                {['detected', 'confirmed_present'].includes(work.explicitStatus) ? '该作品已有显式标识：停止补标并请先复核。本工具不提供去除、遮挡或覆盖已有标识的功能。' :
                  work.explicitStatus === 'review' ? '检测结果待复核：请先在定位页确认有无标识，再补标。' : '检测尚未完成或失败：完成检测后才能补标。'}
              </span>
              <Link className="btn sm" to={`/works/${work.id}/locate`}>去复核</Link>
            </div>
          )}
          <h2 className="section-title" style={{ marginTop: 8 }}>补标设置</h2>
          <div className="form-grid">
            <label htmlFor="f-text">标识文字</label>
            <input id="f-text" className="input" value={text} maxLength={24} onChange={(e) => setText(e.target.value)} aria-describedby="f-text-help" />
            <label htmlFor="f-pos">位置</label>
            <select id="f-pos" className="select input" value={position} onChange={(e) => setPosition(e.target.value)}>{POSITIONS.map((p) => <option key={p}>{p}</option>)}</select>
            <label htmlFor="f-margin">边距</label>
            <input id="f-margin" className="input" type="number" min={0} max={500} value={margin} onChange={(e) => setMargin(Number(e.target.value) || 0)} />
            <label htmlFor="f-ratio">字号</label>
            <div className="row" style={{ gap: 8 }}><input id="f-ratio" type="range" min={5} max={20} step={0.5} value={ratio} onChange={(e) => setRatio(Number(e.target.value))} className="grow" /><span style={{ width: 60 }}>{ratio}%</span></div>
            <label htmlFor="f-style">对比</label>
            <select id="f-style" className="select input" value={style} onChange={(e) => setStyle(e.target.value as 'auto')}><option value="auto">自动</option><option value="dark">深色底板</option><option value="light">浅色底板</option></select>
            <label htmlFor="f-op">底板</label>
            <div className="row" style={{ gap: 8 }}><input id="f-op" type="range" min={50} max={100} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} className="grow" /><span style={{ width: 60 }}>{opacity}%</span></div>
            <label htmlFor="f-name">副本名</label>
            <input id="f-name" className="input" value={copyName} maxLength={120} onChange={(e) => setCopyName(e.target.value)} />
          </div>
          <div id="f-text-help" className="muted" style={{ fontSize: 13 }}>须同时含“人工智能/AI”和“生成/合成”；不得写备案号、认证等背书。字号按画面最短边计，最小 5%。</div>
          {previewErr && <div className="alert error" role="alert" data-testid="preview-error">{previewErr.message}（{previewErr.code}）</div>}
          <label className="checkline"><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} data-testid="rights" /> 我已获得补标授权</label>
          <input className="input" placeholder="授权依据（如：本人原创 / 授权书编号）" value={basis} onChange={(e) => setBasis(e.target.value)} maxLength={300} aria-label="授权依据" data-testid="basis" />
          <input className="input" placeholder="操作人" value={operator} onChange={(e) => setOperator(e.target.value)} maxLength={40} aria-label="操作人" data-testid="operator" />
          <div className="checkline"><Lock size={22} aria-hidden /> 原图不变（另存新副本，原文件只读）</div>
          <button className="btn big primary wide" onClick={save} disabled={saving || blocked} data-testid="save-copy">
            {saving ? <Loader2 className="spin" size={26} /> : <Copy size={26} aria-hidden />} 另存副本
          </button>
          <Link className="btn wide" to={`/works/${work.id}/readback`}>跳过显式补标，只写隐式标识 →</Link>
        </aside>
      </div>
    </>
  )
}
