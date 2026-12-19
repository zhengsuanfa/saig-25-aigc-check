import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ImagePlus, Play, Search, Filter, ArrowRight, CheckCircle2, RotateCcw, XCircle, Loader2, Upload } from 'lucide-react'
import { api, errText, type Batch, type Work } from '../api'
import { AuthedImg, fmtBytes, usePoll, useToast } from '../hooks'
import { FootNote, PageHeader } from '../components/Shell'
import { ExplicitStatus, ImplicitStatus, ReviewBadge } from '../components/Status'

const ACCEPT = 'image/png,image/jpeg,image/webp'

export default function BatchPage() {
  const toast = useToast()
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const [works, setWorks] = useState<Work[] | null>(null)
  const [counts, setCounts] = useState({ all: 0, review: 0, done: 0 })
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [staged, setStaged] = useState<File[]>([])
  const [submitting, setSubmitting] = useState(false)
  const [batch, setBatch] = useState<Batch | null>(null)
  const [over, setOver] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const fileRef = useRef<HTMLInputElement>(null)
  const idemRef = useRef<string>('')
  const tab = params.get('tab') === 'review' ? 'review' : 'all'
  const q = params.get('q') || ''
  const status = params.get('status') || ''

  const load = useCallback(async () => {
    try {
      const r = await api<{ items: Work[]; counts: typeof counts }>('/works')
      setWorks(r.items)
      setCounts(r.counts)
      setLoadErr(null)
      return r.items
    } catch (e) {
      setLoadErr(errText(e))
      throw e
    }
  }, [])

  useEffect(() => { load().catch(() => {}) }, [load])
  const busy = !!works?.some((w) => w.explicitStatus === 'queued' || w.explicitStatus === 'processing')
  usePoll(async () => {
    const items = await load()
    if (batch && !batch.progress.finished) setBatch(await api<Batch>(`/batches/${batch.id}`))
    return !items.some((w) => w.explicitStatus === 'queued' || w.explicitStatus === 'processing')
  }, 1200, busy)

  const addFiles = (list: FileList | File[]) => {
    const arr = Array.from(list)
    setStaged((s) => {
      const seen = new Set(s.map((f) => f.name + f.size))
      return [...s, ...arr.filter((f) => !seen.has(f.name + f.size))]
    })
    idemRef.current = ''
  }

  const start = async () => {
    if (!staged.length) {
      fileRef.current?.click()
      return
    }
    setSubmitting(true)
    if (!idemRef.current) idemRef.current = crypto.randomUUID()
    try {
      const form = new FormData()
      staged.forEach((f) => form.append('files', f, f.name))
      const b = await api<Batch>('/batches', { form, timeoutMs: 120_000, headers: { 'Idempotency-Key': idemRef.current } })
      setBatch(b)
      setStaged([])
      idemRef.current = ''
      const created = b.items.filter((i) => i.outcome === 'created').length
      toast(`已提交 ${b.items.length} 张：新作品 ${created}，重复 ${b.duplicates}，拒绝 ${b.rejected}`, b.rejected ? 'warn' : 'ok')
      await load()
    } catch (e) {
      toast(`提交失败：${errText(e)}`, 'error')
    } finally {
      setSubmitting(false)
    }
  }

  const cancelBatch = async () => {
    if (!batch) return
    try {
      setBatch(await api<Batch>(`/batches/${batch.id}/cancel`, { method: 'POST' }))
      toast('已取消未完成的检测任务', 'warn')
      await load()
    } catch (e) { toast(errText(e), 'error') }
  }

  const retry = async (w: Work) => {
    if (!w.job) return
    try {
      await api(`/jobs/${w.job.id}/retry`, { method: 'POST' })
      toast(`已重新排队：${w.originalName}`)
      await load()
    } catch (e) { toast(errText(e), 'error') }
  }

  const redetectSelected = async () => {
    for (const id of selected) {
      try { await api('/detections', { body: { workId: id } }) } catch (e) { toast(errText(e), 'error') }
    }
    setSelected(new Set())
    toast('已对所选作品重新检测')
    await load()
  }

  const shown = useMemo(() => {
    let list = works || []
    if (tab === 'review') list = list.filter((w) => w.explicitStatus === 'review')
    if (status) list = list.filter((w) => w.explicitStatus === status)
    if (q) {
      const ql = q.toLowerCase()
      list = list.filter((w) => w.originalName.toLowerCase().includes(ql) || w.code.toLowerCase().includes(ql))
    }
    return list
  }, [works, tab, q, status])

  const setParam = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v)
    else p.delete(k)
    setParams(p, { replace: true })
  }

  const total = works?.length || 0
  const finished = works?.filter((w) => !['queued', 'processing'].includes(w.explicitStatus)).length || 0

  return (
    <>
      <PageHeader
        title="批量检查"
        crumb={<span>{batch ? batch.name : '全部批次'}</span>}
        actions={
          <>
            <input ref={fileRef} type="file" accept={ACCEPT} multiple hidden data-testid="file-input" onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = '' }} />
            <button className="btn big" onClick={() => fileRef.current?.click()} disabled={submitting}><ImagePlus size={28} aria-hidden /> 导入图片</button>
            <button className="btn big primary" onClick={start} disabled={submitting} data-testid="start-check">
              {submitting ? <Loader2 className="spin" size={28} aria-hidden /> : <Play size={28} aria-hidden />} 开始检查{staged.length ? `（${staged.length}）` : ''}
            </button>
          </>
        }
      />
      <section className="card" onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); addFiles(e.dataTransfer.files) }}>
        {(staged.length > 0 || over) && (
          <div className={`dropzone ${over ? 'over' : ''}`} style={{ marginBottom: 16 }} data-testid="staged">
            <Upload size={22} aria-hidden />
            <span className="grow">已选择 {staged.length} 张待检查：{staged.slice(0, 6).map((f) => `${f.name}（${fmtBytes(f.size)}）`).join('、')}{staged.length > 6 ? ' …' : ''}</span>
            <button className="btn sm" onClick={() => setStaged([])}>清空</button>
            <button className="btn sm primary" onClick={start} disabled={submitting}>开始检查</button>
          </div>
        )}
        {batch && (
          <div className="col" style={{ marginBottom: 14 }} data-testid="batch-progress">
            <div className="row">
              <strong>{batch.name}</strong>
              <span className="muted">进度 {batch.progress.done}/{batch.progress.total}</span>
              {batch.jobs.failed > 0 && <span className="badge red sm">失败 {batch.jobs.failed}</span>}
              {batch.rejected > 0 && <span className="badge red sm">拒收 {batch.rejected}</span>}
              {batch.duplicates > 0 && <span className="badge blue sm">重复 {batch.duplicates}</span>}
              {!batch.progress.finished && <button className="btn sm danger" onClick={cancelBatch}><XCircle size={16} /> 取消检测</button>}
              <button className="btn sm ghost" onClick={() => setBatch(null)}>收起</button>
            </div>
            <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={batch.progress.total} aria-valuenow={batch.progress.done}>
              <div style={{ width: `${batch.progress.total ? (100 * batch.progress.done) / batch.progress.total : 100}%` }} />
            </div>
            {batch.items.filter((i) => i.outcome === 'rejected').map((i) => (
              <div key={i.id} className="alert error" role="alert"><XCircle size={18} /> <span className="grow">{i.uploadName}：{i.errorMessage}（{i.errorCode}）</span></div>
            ))}
          </div>
        )}
        <div className="toolbar" role="tablist">
          <button role="tab" aria-selected={tab === 'all'} className={`tab ${tab === 'all' ? 'active' : ''}`} onClick={() => setParam('tab', '')}>全部作品 <span>{counts.all}</span></button>
          <button role="tab" aria-selected={tab === 'review'} className={`tab ${tab === 'review' ? 'active' : ''}`} onClick={() => setParam('tab', 'review')} data-testid="tab-review">待复核 <span className="count-pill">{counts.review}</span></button>
          <span className="done-note" data-testid="done-note"><CheckCircle2 size={28} aria-hidden /> 检查完成 {finished}/{total}</span>
          <label className="search"><Search size={20} aria-hidden /><span className="sr-only">搜索</span><input placeholder="搜索作品名称或编号" value={q} onChange={(e) => setParam('q', e.target.value)} /></label>
          <label className="row" style={{ gap: 6 }}><Filter size={20} aria-hidden /><span className="sr-only">按状态筛选</span>
            <select className="filter" value={status} onChange={(e) => setParam('status', e.target.value)} aria-label="按状态筛选">
              <option value="">全部状态</option><option value="detected">已检出</option><option value="not_detected">未检出</option><option value="review">待复核</option>
              <option value="confirmed_present">复核：有标识</option><option value="confirmed_absent">复核：无标识</option><option value="failed">处理失败</option><option value="processing">检测中</option>
            </select>
          </label>
        </div>
        {selected.size > 0 && (
          <div className="row" style={{ marginBottom: 10 }}>
            <span>已选 {selected.size} 件</span>
            <button className="btn sm" onClick={redetectSelected}><RotateCcw size={16} /> 重新检测</button>
          </div>
        )}
        {loadErr && !works && (
          <div className="alert error" role="alert"><span className="grow">读取作品失败：{loadErr}</span><button className="btn sm" onClick={() => load().catch(() => {})}>重试</button></div>
        )}
        {works && works.length === 0 && (
          <div className="empty" data-testid="empty-state">
            <img src="/assets/folder.png" alt="" />
            <h3>还没有作品</h3>
            <p>点击“导入图片”或把 PNG / JPEG / WebP 拖到这里，再点“开始检查”。单张 ≤ 25 MB，原图只读保存。</p>
          </div>
        )}
        {shown.length > 0 && (
          <table className="table" data-testid="works-table">
            <thead>
              <tr>
                <th style={{ width: 56 }}><input type="checkbox" className="check" aria-label="全选" checked={selected.size > 0 && selected.size === shown.length} onChange={(e) => setSelected(e.target.checked ? new Set(shown.map((w) => w.id)) : new Set())} /></th>
                <th>作品</th><th>显式标识</th><th>隐式标识</th><th>复核状态</th><th>操作</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((w) => (
                <tr key={w.id} data-testid="work-row" data-name={w.originalName}>
                  <td><input type="checkbox" className="check" aria-label={`选择 ${w.originalName}`} checked={selected.has(w.id)} onChange={(e) => { const s = new Set(selected); if (e.target.checked) s.add(w.id); else s.delete(w.id); setSelected(s) }} /></td>
                  <td>
                    <div className="work-cell">
                      <button className="link-btn" style={{ padding: 0 }} onClick={() => nav(primaryHref(w))} aria-label={`打开 ${w.originalName}`}>
                        <AuthedImg className="thumb" src={w.fileUrl} alt={w.originalName} />
                      </button>
                      <div style={{ minWidth: 0 }}>
                        <div className="work-name">{w.originalName}</div>
                        <div className="work-code">{w.code}{w.detection?.location && ['detected', 'confirmed_present', 'review'].includes(w.explicitStatus) ? ` · ${w.review?.location || w.detection.location}` : ''}</div>
                        {w.job?.status === 'failed' && <div className="muted" style={{ fontSize: 13 }}>{w.job.errorCode}：{w.job.errorMessage}</div>}
                      </div>
                    </div>
                  </td>
                  <td data-label="显式标识"><ExplicitStatus status={w.explicitStatus} /></td>
                  <td data-label="隐式标识"><ImplicitStatus work={w} /></td>
                  <td data-label="复核状态"><ReviewBadge work={w} /></td>
                  <td data-label="操作"><RowAction w={w} onRetry={() => retry(w)} onCancel={async () => { try { await api(`/jobs/${w.job!.id}/cancel`, { method: 'POST' }); await load() } catch (e) { toast(errText(e), 'error') } }} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {works && works.length > 0 && shown.length === 0 && <div className="empty">没有符合筛选条件的作品。</div>}
        <FootNote />
      </section>
    </>
  )
}

function primaryHref(w: Work) {
  if (['not_detected', 'confirmed_absent'].includes(w.explicitStatus)) return `/works/${w.id}/label`
  return `/works/${w.id}/locate`
}

function RowAction({ w, onRetry, onCancel }: { w: Work; onRetry: () => void; onCancel: () => void }) {
  const s = w.explicitStatus
  if (s === 'failed' || s === 'cancelled') return <button className="link-btn" onClick={onRetry} data-testid="retry"><RotateCcw size={20} /> 重试</button>
  if (s === 'queued' || s === 'processing') return <button className="link-btn" onClick={onCancel}>取消</button>
  if (s === 'detected') return <Link className="link-btn" to={`/works/${w.id}/locate`}>定位标识 <ArrowRight size={22} /></Link>
  if (s === 'review') return <Link className="link-btn" to={`/works/${w.id}/locate`}>复核 <ArrowRight size={22} /></Link>
  if (s === 'not_detected' || s === 'confirmed_absent') return <Link className="link-btn" to={`/works/${w.id}/label`}>补标预览 <ArrowRight size={22} /></Link>
  return <Link className="link-btn" to={`/works/${w.id}/locate`}>查看 <ArrowRight size={22} /></Link>
}
