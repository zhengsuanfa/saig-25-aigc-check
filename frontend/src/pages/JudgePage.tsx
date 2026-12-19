import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Play, Download, FileJson, FileSpreadsheet, Printer, RotateCcw, Upload, Lock, Copy, ListChecks, Loader2, ShieldCheck, AlertTriangle, ExternalLink, PackageOpen } from 'lucide-react'
import { STATIC_DEMO, api, apiBlob, downloadFile, ensureSession, errText, saveSession, setActiveRole, storedSession, type Batch, type SessionInfo, type Work } from '../api'
import { fmtBytes, fmtTime, usePoll, useToast } from '../hooks'
import { VerdictBadge } from '../components/Status'
import { ConsentDialog, SaigJudgeCard } from '../components/Saig'
import type { Consent } from '../api'

type Any = any

const STATE_TEXT: Record<string, [string, string]> = {
  ready: ['green', '就绪'], real: ['green', '真实本地'], not_running: ['amber', '未运行'], not_ready: ['red', '未就绪'],
  unconfigured: ['red', '未配置'], none_required: ['blue', '无需外部服务'],
  available: ['green', '真实可用'], not_configured: ['grey', '未配置'], upstream_error: ['red', '上游故障'], configured: ['amber', '已配置，尚未实测'],
}

export default function JudgePage() {
  const toast = useToast()
  const nav = useNavigate()
  const [ov, setOv] = useState<Any>(null)
  const [ovErr, setOvErr] = useState<string | null>(null)
  const [fixtures, setFixtures] = useState<Any[]>([])
  const [session, setSession] = useState<SessionInfo | null>(storedSession('judge'))
  const [works, setWorks] = useState<Work[]>([])
  const [blindBatch, setBlindBatch] = useState<Batch | null>(null)
  // The authorised sample's work id comes from the batch item it was uploaded as: blind-20 may hold the
  // same bytes under another name, and SHA-256 dedup then keeps that work (and its first name).
  const [authorizedWorkId, setAuthorizedWorkId] = useState<string | null>(null)
  const [seal, setSeal] = useState<Any>(null)
  const [score, setScore] = useState<Any>(null)
  const [cases, setCases] = useState<Any[]>([])
  const [tagFilter, setTagFilter] = useState('')
  const [verdictFilter, setVerdictFilter] = useState('')
  const [running, setRunning] = useState<Set<string>>(new Set())
  const [runAll, setRunAll] = useState(false)
  const [busy, setBusy] = useState('')
  const [resetText, setResetText] = useState('')
  const blindInput = useRef<HTMLInputElement>(null)
  const answerInput = useRef<HTMLInputElement>(null)
  const scriptRef = useRef<HTMLElement>(null)
  const fixRef = useRef<HTMLElement>(null)

  const loadPublic = useCallback(async () => {
    try {
      const [o, f] = await Promise.all([api<Any>('/judge/overview', { role: 'public' }), api<Any>('/judge/fixtures', { role: 'public' })])
      setOv(o)
      setFixtures(f.items)
      setOvErr(null)
    } catch (e) { setOvErr(errText(e)) }
  }, [])

  const loadDemo = useCallback(async () => {
    if (!storedSession('judge')) { setCases((await api<Any>('/judge/cases', { role: 'public' })).items); return }
    try {
      const [w, b, s, sc, c] = await Promise.all([
        api<{ items: Work[] }>('/works', { role: 'judge' }), api<{ items: Batch[] }>('/batches', { role: 'judge' }),
        api<Any>('/judge/seals', { role: 'judge' }), api<Any>('/judge/scores', { role: 'judge' }), api<Any>('/judge/cases', { role: 'judge' }),
      ])
      setWorks(w.items)
      const blind = b.items.find((x) => x.kind === 'blind') || null
      setBlindBatch(blind)
      const authItem = b.items.filter((x) => x.kind !== 'blind').flatMap((x) => x.items).find((i) => i.uploadName === 'authorized.png' && i.workId)
      setAuthorizedWorkId(authItem?.workId || null)
      setSeal(s.items.find((x: Any) => x.batchId === blind?.id) || null)
      setScore(sc.items.find((x: Any) => x.sealId === s.items.find((y: Any) => y.batchId === blind?.id)?.id) || null)
      setCases(c.items)
    } catch (e) {
      if ((e as Any).status === 401) { saveSession(null, 'judge'); setSession(null) }
      toast(errText(e), 'error')
    }
  }, [toast])

  useEffect(() => { loadPublic(); loadDemo() }, [loadPublic, loadDemo])
  usePoll(async () => {
    if (!blindBatch) return true
    const b = await api<Batch>(`/batches/${blindBatch.id}`, { role: 'judge' })
    setBlindBatch(b)
    if (b.progress.finished) { loadDemo(); return true }
  }, 1500, !!blindBatch && !blindBatch.progress.finished)

  const startDemo = async () => {
    setBusy('session')
    try {
      const s = await ensureSession('judge', '评委演示')
      setSession(s)
      toast(`已创建隔离演示空间 ${s.demoCode}`)
      await loadDemo()
      return s
    } catch (e) { toast(errText(e), 'error') } finally { setBusy('') }
  }

  const loadSamples = async () => {
    if (!session && !(await startDemo())) return
    setBusy('load')
    try {
      const r = await api<Any>('/judge/demo/load', { method: 'POST', role: 'judge', timeoutMs: 120_000 })
      setBlindBatch(r.blindBatch)
      toast('已加载 blind-20 与 authorized.png，检测在后台进行')
      await loadDemo()
    } catch (e) { toast(errText(e), 'error') } finally { setBusy('') }
  }

  const importBlind = async (files: FileList) => {
    if (!session && !(await startDemo())) return
    const fd = new FormData()
    Array.from(files).forEach((f) => fd.append('files', f, f.name))
    fd.append('name', `评委导入 ${new Date().toLocaleTimeString('zh-CN', { hour12: false })}`)
    setBusy('import')
    try {
      const b = await api<Batch>('/judge/blind/import', { form: fd, role: 'judge', timeoutMs: 120_000 })
      setBlindBatch(b)
      setSeal(null)
      setScore(null)
      toast(`已导入 ${b.items.length} 张（拒收 ${b.rejected}，重复 ${b.duplicates}）`, b.rejected ? 'warn' : 'ok')
    } catch (e) { toast(errText(e), 'error') } finally { setBusy('') }
  }

  const doSeal = async () => {
    if (!blindBatch) return
    setBusy('seal')
    try {
      setSeal(await api<Any>(`/judge/blind/${blindBatch.id}/seal`, { method: 'POST', role: 'judge' }))
      toast('预测与原图哈希已封存')
    } catch (e) { toast(errText(e), 'error') } finally { setBusy('') }
  }

  const doScore = async (file?: File) => {
    if (!seal) return
    setBusy('score')
    try {
      const fd = new FormData()
      if (file) fd.append('answer', file, file.name)
      setScore(await api<Any>(`/judge/seals/${seal.id}/score`, { form: fd, role: 'judge' }))
    } catch (e) { toast(errText(e), 'error') } finally { setBusy('') }
  }

  const runCase = async (id: string) => {
    if (!session && !(await startDemo())) return
    setRunning((s) => new Set(s).add(id))
    try {
      const r = await api<Any>(`/judge/cases/${id}/run`, { method: 'POST', role: 'judge', timeoutMs: 180_000 })
      setCases((cs) => cs.map((c) => (c.id === id ? { ...c, lastRun: r } : c)))
    } catch (e) { toast(`${id}：${errText(e)}`, 'error') } finally { setRunning((s) => { const n = new Set(s); n.delete(id); return n }) }
  }

  const runAllCases = async () => {
    if (!window.confirm('将在本演示空间真实执行 23 个可自动化用例（本地 OCR 与 ExifTool，无外部费用，约 1–3 分钟）。继续？')) return
    if (!session && !(await startDemo())) return
    setRunAll(true)
    try {
      const r = await api<Any>('/judge/cases/run-all', { method: 'POST', role: 'judge', timeoutMs: 600_000 })
      toast(`批量重测完成：通过 ${r.summary.pass}，未通过 ${r.summary.fail}，阻塞 ${r.summary.blocked}，待人工 ${r.summary.needs_review}`)
      await loadDemo()
    } catch (e) { toast(errText(e), 'error') } finally { setRunAll(false) }
  }

  const reset = async () => {
    if (!session) return
    try {
      await api('/judge/demo/reset', { body: { confirm: resetText }, role: 'judge' })
      toast(`已重置演示空间 ${session.demoCode}`)
      setResetText('')
      setBlindBatch(null); setSeal(null); setScore(null)
      await loadDemo()
    } catch (e) { toast(errText(e), 'error') }
  }

  const goDemo = (path: string) => { setActiveRole('judge'); nav(path) }

  const authorizedWork = works.find((w) => w.id === authorizedWorkId) || works.find((w) => w.originalName === 'authorized.png')
  const authorizedAlias = authorizedWork && authorizedWork.originalName !== 'authorized.png' ? `（= ${authorizedWork.originalName}，哈希相同）` : ''
  const firstDetected = works.find((w) => ['detected', 'confirmed_present', 'review'].includes(w.explicitStatus))
  const scriptLinks = [
    { path: '/judge', label: '本页：题面与素材' },
    { path: '/?space=demo', label: '批量检查（演示空间）' },
    { path: firstDetected ? `/works/${firstDetected.id}/locate?space=demo` : '/?space=demo', label: firstDetected ? `定位 ${firstDetected.originalName}` : '先加载样本' },
    { path: authorizedWork ? `/works/${authorizedWork.id}/label?space=demo` : '/?space=demo', label: authorizedWork ? `补标 authorized.png${authorizedAlias}（含红线拦截）` : '先加载样本' },
    { path: authorizedWork ? `/works/${authorizedWork.id}/readback?space=demo` : '/archive?space=demo', label: '读回比对 → 档案导出' },
  ]

  const shownCases = useMemo(() => cases.filter((c) => (!tagFilter || c.tag === tagFilter) && (!verdictFilter || (c.lastRun?.verdict || 'untested') === verdictFilter)), [cases, tagFilter, verdictFilter])
  const summary = useMemo(() => {
    const s: Record<string, number> = { pass: 0, fail: 0, blocked: 0, needs_review: 0, untested: 0 }
    cases.forEach((c) => { s[c.lastRun?.verdict || 'untested'] += 1 })
    return s
  }, [cases])

  return (
    <div className="judge">
      <div className="judge-top">
        <Link to="/judge" className="brand"><img src="/assets/logo.png" alt="" style={{ width: 48, height: 48 }} /><span>印核</span></Link>
        <span className="judge-tag">评委专页 · SAIG #25</span>
        <span className="grow" />
        <button className="btn sm no-print" onClick={() => { setActiveRole('operator'); nav('/') }}>进入产品</button>
      </div>

      {ovErr && (
        <div className="alert error" role="alert" style={{ marginTop: 16 }}>
          <AlertTriangle /><span className="grow">无法连接本地后端：{ovErr}。<b>现场备用方案</b>：打开仓库中的离线评审页 docs/index.html，按 docs/design/01–05.png 讲解（这些是设计参考图，<b>不是实时执行结果</b>），并展示 evidence/ 中已保存的真实截图与报告，注明拍摄时间。</span>
          <button className="btn sm" onClick={loadPublic}>重试</button>
        </div>
      )}

      <section className="hero">
        <div className="card">
          <div className="muted">{ov ? `${ov.client} · ${ov.seat} · 难度 ${ov.difficulty} · 截止 ${ov.deadline}` : '加载中…'}</div>
          <h1>{ov?.caseNo} {ov?.title || 'AIGC 作品标识和版权自查工具'}</h1>
          <p className="lead">一张作品，从显式标识检查到元数据读回。像素 OCR 本地推理，副本另存，独立进程读回，来源可导出。</p>
          <div className="row no-print">
            <button className="btn primary" onClick={() => { setActiveRole('operator'); nav('/') }}>进入产品</button>
            <button className="btn primary" onClick={() => { scriptRef.current?.scrollIntoView({ behavior: 'smooth' }); if (!session) startDemo() }} data-testid="start-demo"><Play size={20} /> 开始 5 分钟演示</button>
            <button className="btn" onClick={() => fixRef.current?.scrollIntoView({ behavior: 'smooth' })}><Download size={20} /> 下载测试材料</button>
          </div>
          <h3>业务痛点</h3>
          <ul>{ov?.painPoints?.map((p: string) => <li key={p}>{p}</li>)}</ul>
          <h3>需回答的问题</h3>
          <ol>{ov?.questions?.map((p: string) => <li key={p}>{p}</li>)}</ol>
        </div>
        <div className="col">
          <div className="card">
            <h3 style={{ marginTop: 0 }}>评分表（题面）</h3>
            <table className="data-table"><thead><tr><th>验收项</th><th>分</th></tr></thead>
              <tbody>{ov?.scoring?.map((s: Any) => <tr key={s.item}><td>{s.item}</td><td>{s.points}</td></tr>)}</tbody></table>
            <div className="alert error" style={{ marginTop: 12 }}><ShieldCheck size={20} /><span className="grow"><b>红线：</b>{ov?.redLines?.[0]}</span></div>
          </div>
          <div className="card" data-testid="status-panel">
            {STATIC_DEMO && <div className="alert warn" style={{ marginBottom: 10 }} data-testid="static-status-note">静态演示版：下列状态是导出预置数据时本地服务的快照，线上不连接任何后端或模型。</div>}
            <h3 style={{ marginTop: 0 }}>当前 API / 模型 / 数据库状态</h3>
            {ov && (
              <table className="data-table"><tbody>
                <tr><td>API</td><td><span className="badge green sm">就绪</span> v{ov.status.api.version} · {ov.status.api.commit || '—'} · env={ov.status.api.env}</td></tr>
                <tr><td>数据库</td><td><StateBadge s={ov.status.database.state} /> {ov.status.database.kind} · 迁移 {ov.status.database.schemaVersion}</td></tr>
                <tr><td>OCR 模型</td><td><StateBadge s={ov.status.ocr.state} /> {ov.status.ocr.engine}（{ov.status.ocr.mode}）</td></tr>
                <tr><td>独立读取器</td><td><StateBadge s={ov.status.metadataReader.state} /> {ov.status.metadataReader.reader}</td></tr>
                <tr><td>任务 worker</td><td><StateBadge s={ov.status.worker.state} /> 队列 {ov.status.queue.queued} · 运行 {ov.status.queue.running} · 失败 {ov.status.queue.failed}</td></tr>
                <tr><td>SAIG 大模型</td><td data-testid="llm-row"><StateBadge s={ov.status.llm?.state || 'not_configured'} /> {ov.status.llm?.textModel ? `${ov.status.llm.textModel} · ${ov.status.llm.host}` : '未配置（可选）'}</td></tr>
                <tr><td>外部服务</td><td>{ov.status.externalServices.note}</td></tr>
              </tbody></table>
            )}
          </div>
        </div>
      </section>

      {session && <section className="card" style={{ marginBottom: 20 }}><SaigJudgeCard /></section>}

      <section className="card" style={{ marginBottom: 20 }}>
        <h2 className="section-title">开发完成范围</h2>
        <ul className="col" style={{ gap: 6 }}>{ov?.scope?.map((s: Any) => <li key={s.item}><span className={`badge sm ${s.state === 'done' ? 'green' : s.state === 'blocked' ? 'red' : 'grey'}`}>{s.state === 'done' ? '已完成' : s.state === 'blocked' ? '阻塞' : '未做'}</span> {s.item}{s.note ? <span className="muted">（{s.note}）</span> : null}</li>)}</ul>
        <div className="muted">{ov?.disclaimers?.join(' · ')}</div>
      </section>

      <section className="card" style={{ marginBottom: 20 }} ref={scriptRef} data-testid="demo-panel">
        <div className="row"><h2 className="section-title" style={{ margin: 0 }}>5 分钟演示</h2><span className="grow" />
          {session ? <span className="badge blue">演示空间 {session.demoCode}</span> : <button className="btn sm" onClick={startDemo} disabled={busy === 'session'}>创建演示空间</button>}
          <button className="btn sm primary" onClick={loadSamples} disabled={busy === 'load'} data-testid="load-samples">{busy === 'load' ? <Loader2 className="spin" size={16} /> : <PackageOpen size={16} />} 一键加载样本</button>
        </div>
        <p className="muted">演示空间与产品作品库隔离，按演示 ID 分配样本，不含真实个人数据。下方入口会携带本次演示状态打开产品页。</p>
        {ov?.script?.map((s: Any, i: number) => (
          <div className="script-step" key={s.minute}>
            <span className="t">{s.minute}</span>
            <div><b>{s.title}</b><div className="muted">{s.action}</div></div>
            <button className="btn sm" onClick={() => (i === 0 ? fixRef.current?.scrollIntoView({ behavior: 'smooth' }) : goDemo(scriptLinks[i].path))} disabled={i > 0 && !session} data-testid={`script-${i}`}>
              {scriptLinks[i].label} <ExternalLink size={14} />
            </button>
          </div>
        ))}
        {session && (
          <div className="row" style={{ marginTop: 14 }}>
            <input className="input" style={{ maxWidth: 260 }} placeholder={`输入 RESET ${session.demoCode}`} value={resetText} onChange={(e) => setResetText(e.target.value)} aria-label="重置确认短语" data-testid="reset-input" />
            <button className="btn sm danger" onClick={reset} disabled={resetText.trim() !== `RESET ${session.demoCode}`} data-testid="reset-demo"><RotateCcw size={16} /> 重置本次演示</button>
            <span className="muted" style={{ fontSize: 13 }}>只清空演示空间 {session.demoCode} 的数据，不影响产品作品库或其他评委。</span>
          </div>
        )}
      </section>

      <section className="card" style={{ marginBottom: 20 }} ref={fixRef}>
        <h2 className="section-title">测试材料</h2>
        <table className="data-table"><thead><tr><th>文件</th><th>说明</th><th>大小</th><th>SHA-256</th><th></th></tr></thead>
          <tbody>
            {fixtures.map((f) => (
              <tr key={f.name}><td>{f.name}</td><td>{f.description}</td><td>{fmtBytes(f.sizeBytes)}</td><td className="hash">{f.sha256.slice(0, 16)}…</td>
                <td><button className="btn sm" onClick={() => downloadFile(f.url.replace('/api/v1', ''), f.name, 'public').catch((e) => toast(errText(e), 'error'))} data-testid={`fixture-${f.name}`}><Download size={14} /> 下载</button></td></tr>
            ))}
            <tr><td>answer-key.csv</td><td>揭晓用答案及哈希：<b>须先封存本演示空间的预测</b></td><td></td><td></td>
              <td><button className="btn sm" disabled={!seal} onClick={() => downloadFile('/judge/fixtures/answer-key.csv', 'answer-key.csv', 'judge').catch((e) => toast(errText(e), 'error'))}><Lock size={14} /> {seal ? '下载' : '封存后可下载'}</button></td></tr>
          </tbody></table>
      </section>

      <section className="card" style={{ marginBottom: 20 }} data-testid="blind-panel">
        <h2 className="section-title">盲测 20 图：导入 → 检测 → 封存 → 评分</h2>
        <div className="row">
          <button className="btn" onClick={() => blindInput.current?.click()} disabled={busy === 'import'}><Upload size={18} /> 导入评委图片或 ZIP</button>
          <input ref={blindInput} type="file" multiple accept=".zip,image/png,image/jpeg,image/webp" hidden onChange={(e) => { if (e.target.files?.length) importBlind(e.target.files); e.target.value = '' }} data-testid="blind-input" />
          <span className="muted">或用上方“一键加载样本”导入内置 blind-20.zip。上传仅存本机演示空间，不外传。</span>
        </div>
        {blindBatch && (
          <div className="col" style={{ marginTop: 14 }}>
            <div className="row"><b>{blindBatch.name}</b><span className="muted">检测进度 {blindBatch.progress.done}/{blindBatch.progress.total}</span>
              {blindBatch.rejected > 0 && <span className="badge red sm">拒收 {blindBatch.rejected}</span>}
              <Link to="/?space=demo&tab=review" onClick={() => setActiveRole('judge')}>封存前去产品页人工复核 →</Link></div>
            <div className="progress"><div style={{ width: `${blindBatch.progress.total ? (100 * blindBatch.progress.done) / blindBatch.progress.total : 0}%` }} /></div>
            <BlindSaig batchId={blindBatch.id} disabled={!!seal || !blindBatch.progress.finished} />
            <div className="row">
              <button className="btn primary" onClick={doSeal} disabled={!!seal || !blindBatch.progress.finished || busy === 'seal'} data-testid="seal"><Lock size={18} /> {seal ? '已封存' : '封存预测与哈希'}</button>
              <button className="btn primary" onClick={() => doScore()} disabled={!seal || busy === 'score'} data-testid="score"><ListChecks size={18} /> 打开答案评分</button>
              <button className="btn" onClick={() => answerInput.current?.click()} disabled={!seal}>用评委答案 CSV 评分</button>
              <input ref={answerInput} type="file" accept=".csv" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) doScore(f); e.target.value = '' }} />
            </div>
          </div>
        )}
        {seal && (
          <details style={{ marginTop: 12 }} open={!score}>
            <summary>封存记录 {fmtTime(seal.createdAt)} · SHA-256 <span className="mono">{seal.payloadSha256.slice(0, 20)}…</span></summary>
            <table className="data-table" style={{ marginTop: 8 }}><thead><tr><th>文件</th><th>原图 SHA-256</th><th>机器预测</th><th>人工纠正后</th>{seal.payload.saigRequested && <th>SAIG 第二意见</th>}</tr></thead>
              <tbody>{seal.payload.items.map((i: Any) => <tr key={i.uploadName + (i.sha256 || '')}><td>{i.uploadName}</td><td className="hash">{i.sha256 ? i.sha256.slice(0, 16) + '…' : i.rejected}</td><td>{predText(i.machine)}</td><td>{predText(i.human)}</td>{seal.payload.saigRequested && <td>{predText(i.saig || { prediction: 'failed' })}</td>}</tr>)}</tbody></table>
          </details>
        )}
        {score && <ScoreView score={score} />}
      </section>

      <section className="card" style={{ marginBottom: 20 }} data-testid="cases-panel">
        <div className="row">
          <h2 className="section-title" style={{ margin: 0 }}>逐题实测（cases.json）</h2>
          <span className="grow" />
          <select className="filter" value={tagFilter} onChange={(e) => setTagFilter(e.target.value)} aria-label="按标签筛选"><option value="">全部标签</option>{[...new Set(cases.map((c) => c.tag))].map((t) => <option key={t}>{t}</option>)}</select>
          <select className="filter" value={verdictFilter} onChange={(e) => setVerdictFilter(e.target.value)} aria-label="按判定筛选"><option value="">全部判定</option><option value="pass">通过</option><option value="fail">未通过</option><option value="needs_review">待人工</option><option value="blocked">阻塞</option><option value="untested">未测</option></select>
          <button className="btn primary" onClick={runAllCases} disabled={runAll} data-testid="run-all">{runAll ? <Loader2 className="spin" size={18} /> : <Play size={18} />} 批量重测可自动化用例</button>
        </div>
        <div className="stats-auto" style={{ margin: '14px 0' }}>
          {Object.entries(summary).map(([k, v]) => <div className="stat" key={k}><div className="n">{v}</div><div className="l"><VerdictBadge verdict={k} /></div></div>)}
        </div>
        <div className="muted" style={{ fontSize: 13, marginBottom: 10 }}>每题先通过真实 API 独立执行，再与预期比对；待复核结果不自动判通过。示例结果不是老师打分。</div>
        {shownCases.map((c) => (
          <div className="case-row" key={c.id} data-testid="case-row" data-case={c.id}>
            <header>
              <b>{c.id}</b><span className="badge sm grey">{c.tag}</span><span>{c.input}</span>
              <button className="btn sm ghost" aria-label={`复制 ${c.id} 输入`} onClick={() => navigator.clipboard?.writeText(`${c.id} ${c.input}`).then(() => toast('已复制'))}><Copy size={14} /></button>
              <span className="grow" />
              {c.lastRun && <VerdictBadge verdict={c.lastRun.verdict} />}
              <button className="btn sm" onClick={() => runCase(c.id)} disabled={running.has(c.id) || runAll} data-testid={`run-${c.id}`}>{running.has(c.id) ? <Loader2 className="spin" size={14} /> : <Play size={14} />} 单题实测</button>
            </header>
            <div className="case-cols">
              <div><h4>输入</h4>{c.input}</div>
              <div><h4>原始结果</h4>{c.lastRun ? <pre className="json">{JSON.stringify(c.lastRun.result, null, 1)}</pre> : <span className="muted">未执行</span>}</div>
              <div><h4>预期</h4>{c.expected}</div>
              <div><h4>判定</h4>{c.lastRun ? <><VerdictBadge verdict={c.lastRun.verdict} /><div>{c.lastRun.basis}</div><div className="muted">{fmtTime(c.lastRun.startedAt)} · {c.lastRun.durationMs} ms · 真实本地执行</div>{c.lastRun.error && <div style={{ color: 'var(--red-ink)' }}>{c.lastRun.error}</div>}</> : <span className="muted">未测</span>}</div>
            </div>
            {c.lastRun && (
              <details style={{ marginTop: 8 }}>
                <summary>请求记录 {c.lastRun.evidence.requests.length} 条{c.lastRun.evidence.artifacts.length ? ` · 产物 ${c.lastRun.evidence.artifacts.length}` : ''}</summary>
                <table className="data-table"><thead><tr><th>时间</th><th>请求</th><th>状态</th><th>耗时</th><th>requestId</th></tr></thead>
                  <tbody>{c.lastRun.evidence.requests.map((r: Any, i: number) => <tr key={i}><td>{fmtTime(r.startedAt)}</td><td className="mono">{r.method} {r.url}</td><td>{r.status ?? r.error}</td><td>{r.ms} ms</td><td className="mono">{r.requestId}</td></tr>)}</tbody></table>
                {c.lastRun.evidence.artifacts.map((a: Any) => <button key={a.id} className="btn sm" style={{ marginTop: 6 }} onClick={() => downloadFile(a.url.replace('/api/v1', ''), a.filename, 'judge').catch((e) => toast(errText(e), 'error'))}><Download size={14} /> {a.filename}</button>)}
              </details>
            )}
          </div>
        ))}
      </section>

      <section className="card no-print">
        <h2 className="section-title">导出结果</h2>
        <p className="muted">报告含题号、环境、版本、用例、证据链接、真实/沙箱标识、通过/失败/阻塞/未测与判定依据。表头注明：示例分不是老师打分。</p>
        <div className="row">
          <button className="btn" disabled={!session} onClick={() => downloadFile('/judge/report?format=json', 'judge-report-25.json', 'judge').catch((e) => toast(errText(e), 'error'))} data-testid="export-json"><FileJson size={18} /> 导出 JSON</button>
          <button className="btn" disabled={!session} onClick={() => downloadFile('/judge/report?format=csv', 'judge-report-25.csv', 'judge').catch((e) => toast(errText(e), 'error'))} data-testid="export-csv"><FileSpreadsheet size={18} /> 导出 CSV</button>
          <Link className="btn" to="/judge/report"><Printer size={18} /> 可打印报告</Link>
        </div>
      </section>
    </div>
  )
}

function predText(p: Any) {
  const t: Record<string, string> = { visible: '有标识', absent: '未检出', pending: '待复核', failed: '失败', not_requested: '未送（计待复核）' }
  return `${t[p.prediction] || p.prediction}${p.location && p.prediction === 'visible' ? ' · ' + p.location : ''}`
}

function StateBadge({ s }: { s: string }) {
  const [cls, text] = STATE_TEXT[s] || ['grey', s]
  return <span className={`badge sm ${cls}`}>{text}</span>
}

function ScoreView({ score }: { score: Any }) {
  const r = score.report
  const Block = ({ m, title }: { m: Any; title: string }) => (
    <div className="card" style={{ boxShadow: 'none', border: '1px solid var(--line)' }} data-testid={`score-${m.which}`}>
      <h3 style={{ marginTop: 0 }}>{title}</h3>
      <div className="grid-3">
        <div className="stat"><div className="n">{m.correct}/{m.denominator}</div><div className="l">判断正确（准确率 {(m.accuracy * 100).toFixed(1)}%）</div></div>
        <div className="stat"><div className="n">{m.locationCorrect}/{m.locationChecked}</div><div className="l">有标识样本位置正确</div></div>
        <div className="stat"><div className="n">{m.counts.pending + m.counts.failed}</div><div className="l">待复核 {m.counts.pending} · 失败 {m.counts.failed}（计入分母）</div></div>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        {['TP', 'TN', 'FP', 'FN'].map((k) => <span key={k} className="badge sm blue">{k} {m.counts[k]}</span>)}
        <span className="muted">正样本 {m.positives} · 负样本 {m.negatives}</span>
        <span className={`badge sm ${m.threshold.meetsBrief ? 'green' : 'red'}`}>{m.threshold.meetsBrief ? '达到题面 ≥18/20 底线' : '未达题面 18/20'}</span>
        {m.correct === m.denominator && <span className="badge sm green">全部正确 {m.correct}/{m.denominator}</span>}
      </div>
    </div>
  )
  return (
    <div className="col" style={{ marginTop: 14 }} data-testid="score-view">
      <div className="muted">答案来源 {score.answerSource} · 答案 SHA-256 {score.answerSha256.slice(0, 16)}… · 封存 {r.sealSha256.slice(0, 16)}… · {r.note}</div>
      {r.machine.locationRule && <div className="muted" data-testid="location-rule">{r.machine.locationRule}</div>}
      <div className="grid-2"><Block m={r.machine} title="机器预测（封存，人工纠正前）" /><Block m={r.human} title="人工纠正后（封存前完成的复核）" /></div>
      {r.saig && <><Block m={r.saig} title="SAIG 第二意见（外部大模型，单独报告）" /><div className="muted" data-testid="saig-score-note">{r.saig.source}。未送或失败的样本按待复核/失败计入分母；本地两套预测不受影响。</div></>}
      <table className="data-table"><thead><tr><th>答案</th><th>文件</th><th>真值</th><th>机器</th><th>判定</th><th>人工后</th><th>判定</th>{r.saig && <><th>SAIG</th><th>判定</th></>}</tr></thead>
        <tbody>{r.machine.rows.map((row: Any, i: number) => {
          const h = r.human.rows[i]
          return <tr key={row.sha256}><td>{row.answerId}</td><td>{row.uploadName || '—'}</td><td>{row.truthVisible ? `有 · ${row.truthLocation || '—'}` : '无'}{row.truthVisible && row.truthLocationNormalized && row.truthLocationNormalized !== row.truthLocation ? <span className="muted">（按“{row.truthLocationNormalized}”比对）</span> : null}</td>
            <td>{predText({ prediction: row.prediction, location: row.predictedLocation })}</td><td><span className={`badge sm ${row.correct ? 'green' : 'red'}`}>{row.verdict}</span></td>
            <td>{predText({ prediction: h.prediction, location: h.predictedLocation })}</td><td><span className={`badge sm ${h.correct ? 'green' : 'red'}`}>{h.verdict}</span></td>
            {r.saig && (() => { const g = r.saig.rows[i]; return <><td>{predText({ prediction: g.prediction, location: g.predictedLocation })}</td><td><span className={`badge sm ${g.correct ? 'green' : 'red'}`}>{g.verdict}</span></td></> })()}</tr>
        })}</tbody></table>
      <button className="btn sm" style={{ alignSelf: 'flex-start' }} onClick={async () => { const { blob } = await apiBlob(`/judge/scores`, { role: 'judge' }); const u = URL.createObjectURL(blob); window.open(u) }}>查看评分原始 JSON</button>
    </div>
  )
}

/** Judge-only, explicit: send the blind batch to SAIG for a separate, third prediction set (before sealing). */
function BlindSaig({ batchId, disabled }: { batchId: string; disabled: boolean }) {
  const toast = useToast()
  const [scope, setScope] = useState<'eligible' | 'all'>('eligible')
  const [info, setInfo] = useState<{ enabled: boolean; configured: boolean; host: string | null; counts: Record<string, number> } | null>(null)
  const [plan, setPlan] = useState<{ wouldSend: number; host: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    try { setInfo(await api<Any>(`/second-opinions?batchId=${batchId}`, { role: 'judge' })) } catch { /* shown via actions */ }
  }, [batchId])
  useEffect(() => { load() }, [load])
  usePoll(async () => { await load(); return !info || (info.counts.queued + info.counts.running === 0) }, 1500, !!info && info.counts.queued + info.counts.running > 0)
  const toggle = async (enabled: boolean) => {
    try { await api('/settings/second-opinion', { method: 'PUT', body: { enabled }, role: 'judge' }); await load() } catch (e) { toast(errText(e), 'error') }
  }
  const prepare = async () => {
    try { setPlan(await api<Any>(`/judge/blind/${batchId}/second-opinions`, { body: { scope, dryRun: true }, role: 'judge' })) } catch (e) { toast(errText(e), 'error') }
  }
  const send = async (consent: Consent) => {
    setPlan(null); setBusy(true)
    try { const r = await api<Any>(`/judge/blind/${batchId}/second-opinions`, { body: { scope, consent }, role: 'judge' }); toast(`已排队 ${r.queued} 张送 SAIG（计费 ${r.paidCalls} 次）`); await load() } catch (e) { toast(errText(e), 'error') } finally { setBusy(false) }
  }
  if (!info) return null
  const c = info.counts
  return (
    <div className="saig-panel" data-testid="blind-saig">
      <div className="row">
        <b>SAIG 第二意见（可选，默认关闭）</b>
        <label className="check-row" style={{ margin: 0 }}><input type="checkbox" checked={info.enabled} disabled={!info.configured || disabled} onChange={(e) => toggle(e.target.checked)} data-testid="blind-saig-enable" /> 开启</label>
        <span className="grow" />
        {(c.ok + c.failed + c.queued + c.running > 0) && <span className="muted">已送 {c.ok + c.failed + c.queued + c.running}：成功 {c.ok} · 失败 {c.failed} · 进行中 {c.queued + c.running}</span>}
      </div>
      {!info.configured && <div className="muted">SAIG 未配置：盲测只用本地检测（默认就是这样）。</div>}
      {info.configured && info.enabled && (
        <div className="row">
          <select className="filter" value={scope} onChange={(e) => setScope(e.target.value as 'eligible' | 'all')} aria-label="送审范围" disabled={disabled}>
            <option value="eligible">只送待复核/低置信度</option><option value="all">全部送审</option>
          </select>
          <button className="btn sm" onClick={prepare} disabled={disabled || busy || c.queued + c.running > 0} data-testid="blind-saig-send">送 SAIG 第二意见</button>
          <span className="muted">结果作为第三套预测单独封存、单独计分；本地预测不变。</span>
        </div>
      )}
      {plan && (plan.wouldSend === 0
        ? <div className="alert info">按当前范围没有需要上传的图片。<button className="btn sm" onClick={() => setPlan(null)}>知道了</button></div>
        : <ConsentDialog title="盲测送 SAIG 第二意见" what={`盲测批次中 ${plan.wouldSend} 张图片的图像像素（服务端重新编码，不含文件名、元数据与答案）`} host={plan.host} calls={plan.wouldSend} onConfirm={send} onClose={() => setPlan(null)} />)}
    </div>
  )
}
