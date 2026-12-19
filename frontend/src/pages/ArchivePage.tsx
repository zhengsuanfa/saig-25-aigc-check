import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Download, Layers, Brush, User, CalendarDays, Link2, Plus, Eye, Info, Save, FileUp, Loader2, X, CheckCircle2, AlertTriangle } from 'lucide-react'
import { api, downloadFile, errText, STATUS_TEXT, type Artifact, type Source, type Work } from '../api'
import { AuthedImg, fmtBytes, fmtTime, useToast } from '../hooks'
import { FootNote, PageHeader } from '../components/Shell'
import { AssistPanel } from '../components/Saig'

interface Options { sourceCategories: string[]; creationMethods: string[] }
interface ExportResult { id: string; filename: string; sha256: string; sizeBytes: number; rowCount: number; unregistered: { code: string; originalName: string }[]; downloadUrl: string }
interface ImportResult { rowCount: number; matched: number; ok: boolean; problems: { row: number; column: string | null; problem: string }[]; fileSha256: string }

const today = () => new Date().toLocaleDateString('sv-SE')

export default function ArchivePage() {
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const [works, setWorks] = useState<Work[] | null>(null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const selId = params.get('work')
  const [source, setSource] = useState<Source | null>(null)
  const [arts, setArts] = useState<Artifact[]>([])
  const [form, setForm] = useState({ sourceCategory: '', creationMethod: '', registrant: '', registeredOn: today(), licenseScope: '', rightsHolder: '', contact: '', linkedArtifactId: '', note: '' })
  const [saving, setSaving] = useState(false)
  const [missing, setMissing] = useState<string[]>([])
  const [exportOpen, setExportOpen] = useState(false)
  const evRef = useRef<HTMLInputElement>(null)

  const loadList = useCallback(async () => {
    try {
      const [w, o] = await Promise.all([api<{ items: Work[] }>('/works'), api<Options>('/sources/options')])
      setWorks(w.items)
      setOpts(o)
      setErr(null)
      if (!selId && w.items[0]) setParams({ work: w.items[0].id }, { replace: true })
    } catch (e) { setErr(errText(e)) }
  }, [selId, setParams])
  useEffect(() => { loadList() }, [loadList])

  // the form stays disabled until THIS work's record has loaded, so early typing is never overwritten,
  // and a slow answer for a previously selected work is ignored
  const [loadedFor, setLoadedFor] = useState<string | null>(null)
  const selRef = useRef(selId)
  selRef.current = selId
  const loadSel = useCallback(async () => {
    if (!selId) return
    setLoadedFor(null)
    try {
      const [s, a] = await Promise.all([api<{ items: Source[] }>(`/sources?workId=${selId}`), api<{ items: Artifact[] }>(`/artifacts?workId=${selId}`)])
      if (selRef.current !== selId) return
      const src = s.items[0] || null
      setSource(src)
      setArts(a.items)
      setMissing([])
      setForm(src ? {
        sourceCategory: src.sourceCategory, creationMethod: src.creationMethod, registrant: src.registrant, registeredOn: src.registeredOn,
        licenseScope: src.licenseScope, rightsHolder: src.rightsHolder || '', contact: '', linkedArtifactId: src.linkedArtifact?.id || '', note: src.note || '',
      } : { sourceCategory: '', creationMethod: '', registrant: localStorage.getItem('yinhe.reviewer') || '', registeredOn: today(), licenseScope: '', rightsHolder: '', contact: '', linkedArtifactId: a.items[0]?.id || '', note: '' })
      setLoadedFor(selId)
    } catch (e) { toast(errText(e), 'error') }
  }, [selId, toast])
  useEffect(() => { loadSel() }, [loadSel])

  const work = works?.find((w) => w.id === selId) || null

  const save = async () => {
    const req: [keyof typeof form, string][] = [['sourceCategory', '素材来源'], ['creationMethod', '创作方式'], ['registrant', '登记人'], ['registeredOn', '登记日期'], ['licenseScope', '许可范围']]
    const miss = req.filter(([k]) => !String(form[k]).trim()).map(([k]) => k)
    setMissing(miss)
    if (miss.length) { toast(`请填写：${req.filter(([k]) => miss.includes(k)).map(([, l]) => l).join('、')}`, 'warn'); return }
    setSaving(true)
    try {
      const s = await api<Source>('/sources', { body: { workId: selId, ...form, rightsHolder: form.rightsHolder || null, contact: form.contact || null, linkedArtifactId: form.linkedArtifactId || null, note: form.note || null } })
      setSource(s)
      localStorage.setItem('yinhe.reviewer', form.registrant)
      toast('登记已保存（登记不代表权属认定）')
      loadList()
    } catch (e) { toast(errText(e), 'error') } finally { setSaving(false) }
  }

  const addEvidence = async (f: File) => {
    if (!source) { toast('请先保存登记，再添加凭据', 'warn'); return }
    const fd = new FormData()
    fd.append('file', f, f.name)
    try { setSource(await api<Source>(`/sources/${source.id}/evidence`, { form: fd })); toast(`已添加凭据 ${f.name}`) } catch (e) { toast(errText(e), 'error') }
  }

  const inv = (k: string) => (missing.includes(k) ? 'true' : undefined)

  return (
    <>
      <PageHeader title="作品档案" crumb={<span>来源登记</span>} actions={
        <button className="btn big primary" onClick={() => setExportOpen(true)} data-testid="open-export"><Download size={28} aria-hidden /> 导出登记表 CSV</button>
      } />
      <section className="card">
        {err && <div className="alert error" role="alert"><span className="grow">{err}</span><button className="btn sm" onClick={loadList}>重试</button></div>}
        {works && works.length === 0 && <div className="empty"><h3>还没有作品</h3><p>先在“批量检查”导入作品，再登记来源。</p></div>}
        {works && works.length > 0 && (
          <div className="split-archive">
            <div style={{ borderRight: '1px solid var(--line)', paddingRight: 18 }}>
              <div className="toolbar"><span className="tab active">全部作品 {works.length}</span></div>
              <div style={{ maxHeight: '68vh', overflow: 'auto' }} role="listbox" aria-label="作品列表">
                {works.map((w) => (
                  <button key={w.id} role="option" aria-selected={w.id === selId} className={`list-item ${w.id === selId ? 'active' : ''}`} onClick={() => setParams({ work: w.id })} data-testid="archive-item">
                    <AuthedImg className="thumb sm" src={w.fileUrl} alt={w.originalName} />
                    <span style={{ minWidth: 0 }}>
                      <span className="work-name" style={{ display: 'block', fontSize: 19 }}>{w.originalName}</span>
                      <span className="work-code">{w.code} {w.source ? <span className="badge green sm">已登记</span> : <span className="badge amber sm">未登记</span>}</span>
                    </span>
                  </button>
                ))}
              </div>
            </div>
            {work && opts && (
              <div className="col" data-testid="source-form">
                <div className="row">
                  <AuthedImg className="thumb" src={work.fileUrl} alt={work.originalName} />
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 28, fontWeight: 700 }}>{work.originalName} <span className="muted" style={{ fontWeight: 400 }}>{work.code}</span></div>
                    <div className="hash">SHA-256 {work.sha256}</div>
                    <div className="muted" style={{ fontSize: 14 }}>{work.width}×{work.height} · {fmtBytes(work.sizeBytes)} · 显式 {STATUS_TEXT[work.explicitStatus] || work.explicitStatus} · 隐式 {work.implicit?.hasLabel ? '有' : '无'}</div>
                  </div>
                </div>
                <div className="band">来源登记 {source && <span className="muted" style={{ fontSize: 13, fontWeight: 400 }}>更新于 {fmtTime(source.updatedAt)}</span>}</div>
                <fieldset disabled={loadedFor !== selId} aria-busy={loadedFor !== selId} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }} className="col">
                <div className="grid-2" style={{ gap: 14 }}>
                  <Field icon={<Layers size={22} />} label="素材来源" id="s-cat"><select id="s-cat" className="input select" aria-invalid={inv('sourceCategory')} value={form.sourceCategory} onChange={(e) => setForm({ ...form, sourceCategory: e.target.value })} data-testid="s-cat"><option value="">请选择</option>{opts.sourceCategories.map((c) => <option key={c}>{c}</option>)}</select></Field>
                  <Field icon={<Brush size={22} />} label="创作方式" id="s-method"><select id="s-method" className="input select" aria-invalid={inv('creationMethod')} value={form.creationMethod} onChange={(e) => setForm({ ...form, creationMethod: e.target.value })} data-testid="s-method"><option value="">请选择</option>{opts.creationMethods.map((c) => <option key={c}>{c}</option>)}</select></Field>
                  <Field icon={<User size={22} />} label="登记人" id="s-reg"><input id="s-reg" className="input" aria-invalid={inv('registrant')} value={form.registrant} maxLength={40} onChange={(e) => setForm({ ...form, registrant: e.target.value })} data-testid="s-registrant" /></Field>
                  <Field icon={<CalendarDays size={22} />} label="登记日期" id="s-date"><input id="s-date" type="date" className="input" aria-invalid={inv('registeredOn')} value={form.registeredOn} onChange={(e) => setForm({ ...form, registeredOn: e.target.value })} /></Field>
                  <Field icon={<Info size={22} />} label="许可范围" id="s-lic"><input id="s-lic" className="input" aria-invalid={inv('licenseScope')} value={form.licenseScope} maxLength={300} onChange={(e) => setForm({ ...form, licenseScope: e.target.value })} placeholder="如：仅限本刊 2026 年度使用" data-testid="s-license" /></Field>
                  <Field icon={<User size={22} />} label="权利人" id="s-holder"><input id="s-holder" className="input" value={form.rightsHolder} maxLength={80} onChange={(e) => setForm({ ...form, rightsHolder: e.target.value })} /></Field>
                  <Field icon={<User size={22} />} label="联系方式" id="s-contact"><input id="s-contact" className="input" value={form.contact} maxLength={80} onChange={(e) => setForm({ ...form, contact: e.target.value })} placeholder={source?.contactMasked ? `已存：${source.contactMasked}（导出时脱敏）` : '导出时脱敏'} /></Field>
                  <Field icon={<Link2 size={22} />} label="关联副本" id="s-art"><select id="s-art" className="input select" value={form.linkedArtifactId} onChange={(e) => setForm({ ...form, linkedArtifactId: e.target.value })}><option value="">无</option>{arts.map((a) => <option key={a.id} value={a.id}>{a.filename}（{a.kind === 'metadata_copy' ? '隐式' : '显式'}）</option>)}</select></Field>
                </div>
                <Field icon={<Info size={22} />} label="备注" id="s-note"><input id="s-note" className="input" value={form.note} maxLength={500} onChange={(e) => setForm({ ...form, note: e.target.value })} /></Field>
                </fieldset>
                <div className="band">凭据附件 <button className="btn sm" onClick={() => evRef.current?.click()} disabled={!source}><Plus size={18} /> 添加凭据</button></div>
                <input ref={evRef} type="file" hidden accept="application/pdf,image/png,image/jpeg" onChange={(e) => { const f = e.target.files?.[0]; if (f) addEvidence(f); e.target.value = '' }} data-testid="evidence-input" />
                {!source && <div className="muted">保存登记后可添加凭据（PDF / PNG / JPEG，≤ 10 MB）。</div>}
                {source?.evidence.map((ev) => (
                  <div key={ev.id} className="evidence-row">
                    <span className="pdf-icon" aria-hidden>{ev.mime === 'application/pdf' ? 'PDF' : 'IMG'}</span>
                    <span className="grow">{ev.filename} <span className="hash">{ev.sha256.slice(0, 16)}… · {fmtBytes(ev.sizeBytes)}</span></span>
                    <button className="icon-btn" style={{ width: 44, height: 40 }} aria-label={`下载 ${ev.filename}`} onClick={() => downloadFile(ev.downloadUrl.replace('/api/v1', ''), ev.filename).catch((e) => toast(errText(e), 'error'))}><Eye size={20} /></button>
                  </div>
                ))}
                <div className="row" style={{ marginTop: 8 }}>
                  <span className="row" style={{ gap: 8, color: 'var(--ink-2)', fontSize: 17 }}><Info size={22} /> 登记不代表权属认定</span>
                  <span className="grow" />
                  <button className="btn big primary" onClick={save} disabled={saving || loadedFor !== selId} data-testid="save-source">{saving ? <Loader2 className="spin" /> : <Save size={24} />} 保存登记</button>
                </div>
                {source && selId && <AssistPanel workId={selId} kind="source_summary" title="来源摘要（SAIG 文本模型）" what="本作品已保存的来源登记字段（权利人、登记人已脱敏；不含联系方式与附件内容）" />}
              </div>
            )}
          </div>
        )}
        <FootNote />
      </section>
      {exportOpen && <ExportDialog onClose={() => setExportOpen(false)} />}
    </>
  )
}

function Field({ icon, label, id, children }: { icon: JSX.Element; label: string; id: string; children: JSX.Element }) {
  return (
    <div className="row" style={{ gap: 10, flexWrap: 'nowrap' }}>
      <span aria-hidden style={{ color: 'var(--ink-2)' }}>{icon}</span>
      <label htmlFor={id} style={{ width: 80, flex: 'none', fontSize: 17 }}>{label}</label>
      <div className="grow" style={{ minWidth: 0 }}>{children}</div>
    </div>
  )
}

function ExportDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const [res, setRes] = useState<ExportResult | null>(null)
  const [imp, setImp] = useState<ImportResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  const closeFn = useRef(onClose)
  closeFn.current = onClose
  const idemKey = useRef(`exp-${Date.now()}-${Math.random().toString(36).slice(2)}`)

  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && closeFn.current()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    let alive = true
    ;(async () => {
      setBusy(true)
      // one export per dialog opening; the Idempotency-Key makes a StrictMode double-run or a retry replay the same export
      try { const r = await api<ExportResult>('/exports', { body: { format: 'csv' }, headers: { 'Idempotency-Key': idemKey.current } }); if (alive) setRes(r) } catch (e) { if (alive) setErr(errText(e)) } finally { if (alive) setBusy(false) }
    })()
    return () => { alive = false }
  }, [])

  const reimport = async (f: File) => {
    const fd = new FormData()
    fd.append('file', f, f.name)
    try { setImp(await api<ImportResult>('/exports/import', { form: fd })) } catch (e) { toast(errText(e), 'error') }
  }

  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-labelledby="exp-title" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" data-testid="export-dialog">
        <div className="row"><h2 id="exp-title">导出登记表</h2><span className="grow" /><button ref={closeRef} className="icon-btn" style={{ width: 40, height: 40 }} aria-label="关闭" onClick={onClose}><X size={20} /></button></div>
        {busy && <div className="row"><Loader2 className="spin" /> 正在生成 CSV…</div>}
        {err && <div className="alert error" role="alert">{err}</div>}
        {res && (
          <div className="col">
            <div className="alert ok"><CheckCircle2 size={20} /><span className="grow">已生成 <b>{res.filename}</b>：{res.rowCount} 行，{fmtBytes(res.sizeBytes)}。UTF-8（含 BOM）；以 = + - @ 开头的单元格已加前缀防公式执行；联系方式已脱敏。</span></div>
            <div className="hash">SHA-256 {res.sha256}</div>
            {res.unregistered.length > 0 && <div className="alert warn"><AlertTriangle size={18} /><span className="grow">{res.unregistered.length} 件作品尚未登记来源：{res.unregistered.slice(0, 8).map((u) => u.code).join('、')}{res.unregistered.length > 8 ? '…' : ''}</span></div>}
            <button className="btn primary" onClick={() => downloadFile(res.downloadUrl.replace('/api/v1', ''), res.filename).catch((e) => toast(errText(e), 'error'))} data-testid="download-csv"><Download size={20} /> 下载 CSV</button>
            <button className="btn" onClick={() => fileRef.current?.click()}><FileUp size={20} /> 重新导入校验</button>
            <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) reimport(f); e.target.value = '' }} data-testid="import-input" />
            {imp && (
              <div className={`alert ${imp.ok ? 'ok' : 'warn'}`} data-testid="import-result">
                <span className="grow">
                  读回 {imp.rowCount} 行，哈希对应 {imp.matched} 行，问题 {imp.problems.length} 个。
                  {imp.problems.slice(0, 10).map((p, i) => <div key={i}>第 {p.row} 行{p.column ? ` · ${p.column}` : ''}：{p.problem}</div>)}
                </span>
              </div>
            )}
          </div>
        )}
        <div className="muted" style={{ fontSize: 13, marginTop: 14 }}>登记不代表权属认定；检测不是法律意见。导出文件存于本地工作区，导出记录可在接口 GET /api/v1/exports 查询。{fmtTime(new Date().toISOString())}</div>
        <div className="row" style={{ marginTop: 14 }}><span className="grow" /><button className="btn" onClick={onClose}>返回档案</button></div>
      </div>
    </div>
  )
}
