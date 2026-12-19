import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Lock, Check, X, RefreshCw, FolderOpen, Download, FileSearch, Loader2, AlertTriangle, ShieldAlert } from 'lucide-react'
import { api, ApiError, downloadFile, errText, type Artifact, type Readback, type Work } from '../api'
import { AuthedImg, fmtTime, useToast } from '../hooks'
import { Fx } from '../components/Fx'
import { FootNote, PageHeader } from '../components/Shell'

const FIELD_HELP: Record<string, string> = {
  Label: '生成合成标签：1 属于 / 2 可能为 / 3 疑似为',
  ContentProducer: '生成合成服务提供者名称或编码',
  ProduceID: '内容制作编号',
  ReservedCode1: '预留字段 1（生成方安全防护信息，可空）',
  ContentPropagator: '内容传播服务提供者（GB 45438-2025 附录 E 注 1：生成方首次写入时同 ContentProducer）',
  PropagateID: '内容传播编号（附录 E 注 1：生成方首次写入时同 ProduceID）',
  ReservedCode2: '预留字段 2（传播方安全防护信息，可空）',
}

export default function ReadbackPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const toast = useToast()
  const artifactId = params.get('artifact')
  const sourceParam = params.get('source')
  const [work, setWork] = useState<Work | null>(null)
  const [arts, setArts] = useState<Artifact[]>([])
  const [rb, setRb] = useState<Readback | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [srcSel, setSrcSel] = useState<string>(sourceParam || 'work')
  const [form, setForm] = useState({ Label: '1', ContentProducer: '', ProduceID: '', ReservedCode1: '' })
  const [rights, setRights] = useState(false)
  const [basis, setBasis] = useState('')
  const [operator, setOperator] = useState(localStorage.getItem('yinhe.reviewer') || '')
  const [readInfo, setReadInfo] = useState<any>(null)
  const idem = useRef('')

  const load = useCallback(async () => {
    try {
      const [w, a] = await Promise.all([api<Work>(`/works/${id}`), api<{ items: Artifact[] }>(`/artifacts?workId=${id}`)])
      setWork(w)
      setArts(a.items)
      if (artifactId) {
        const r = await api<{ items: Readback[] }>(`/metadata/readbacks?artifactId=${artifactId}`)
        setRb(r.items[0] || null)
      } else setRb(null)
      setForm((f) => (f.ProduceID ? f : { ...f, ProduceID: `${w.code}-${w.sha256.slice(0, 8)}` }))
      setErr(null)
    } catch (e) { setErr(errText(e)) }
  }, [id, artifactId])
  useEffect(() => { load() }, [load])

  const artifact = useMemo(() => arts.find((a) => a.id === artifactId) || null, [arts, artifactId])
  // propagation elements the server filled from the producer elements (GB 45438-2025 Annex E b) note 1)
  const filledFrom: Record<string, string> = Object.fromEntries(((artifact?.params?.propagationFilled || []) as { field: string; from: string }[]).map((f) => [f.field, f.from]))
  const sources = arts.filter((a) => a.kind === 'authorized_copy')
  // already-written copies are listed too, so the refusal (one implicit label only, never overwritten) can be shown
  const labelled = arts.filter((a) => a.kind === 'metadata_copy')

  const write = async () => {
    if (!rights) { toast('请先确认权利与授权', 'warn'); return }
    setBusy(true)
    if (!idem.current) idem.current = crypto.randomUUID()
    try {
      const target = srcSel === 'work' ? { workId: id } : { artifactId: srcSel }
      const r = await api<{ artifact: Artifact; readback: Readback }>('/metadata/write-copy', {
        body: { ...target, ...form, rightsConfirmed: rights, authorizationBasis: basis, operator }, headers: { 'Idempotency-Key': idem.current }, timeoutMs: 60_000 })
      idem.current = ''
      toast(r.readback.status === 'match' ? '已写入副本，独立读回逐字段一致' : `已写入副本，读回结果：${r.readback.status}`, r.readback.status === 'match' ? 'ok' : 'warn')
      setParams({ artifact: r.artifact.id })
    } catch (e) {
      // a definite server answer ends this attempt; a network error / timeout keeps the key so a retry is replayed safely
      if (e instanceof ApiError && e.status > 0) idem.current = ''
      toast(errText(e), 'error')
    } finally { setBusy(false) }
  }

  const reverify = async () => {
    if (!artifactId) return
    setBusy(true)
    try {
      const r = await api<Readback>('/metadata/verify', { body: { artifactId }, timeoutMs: 60_000 })
      setRb(r)
      toast(`重新读回完成：${r.status === 'match' ? '一致' : r.status}`)
    } catch (e) { toast(errText(e), 'error') } finally { setBusy(false) }
  }

  const readSource = async () => {
    try {
      const target = srcSel === 'work' ? { workId: id } : { artifactId: srcSel }
      setReadInfo(await api('/metadata/read', { body: target, timeoutMs: 60_000 }))
    } catch (e) { toast(errText(e), 'error') }
  }

  if (err) return <><PageHeader title="隐式标识读回比对" /><div className="alert error" role="alert"><span className="grow">{err}</span><button className="btn sm" onClick={load}>重试</button></div></>
  if (!work) return <><PageHeader title="隐式标识读回比对" /><div className="empty" aria-busy="true">加载中…</div></>

  const matched = rb?.rows.filter((r) => r.status === 'match').length || 0
  const checks = rb?.checks || {}
  const parent = artifact?.parentArtifactId ? arts.find((a) => a.id === artifact.parentArtifactId) : null

  return (
    <>
      <PageHeader title="隐式标识读回比对" crumb={<span>{work.code}</span>} actions={<Link className="btn big" to="/"><ArrowLeft size={26} aria-hidden /> 返回列表</Link>} />
      <section className="card">
        <div className="row" style={{ paddingBottom: 18, borderBottom: '1px solid var(--line)' }}>
          {artifact ? <AuthedImg className="thumb" src={`${artifact.downloadUrl}?inline=1`} alt={artifact.filename} /> : <AuthedImg className="thumb" src={work.fileUrl} alt={work.originalName} />}
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 26, fontWeight: 700 }} data-testid="copy-name">{artifact ? artifact.filename : '尚未写入副本'}</div>
            <div className="muted" style={{ fontSize: 19 }}>来源：{parent ? `${parent.filename} ← ` : ''}{work.originalName} · {work.code}</div>
            {artifact && <div className="hash">副本 SHA-256 {artifact.sha256}</div>}
          </div>
          <span className="grow" />
          <span className={`badge ${checks.originalUnchanged === false ? 'red' : 'green'}`} style={{ fontSize: 20, padding: '10px 20px' }} data-testid="original-unchanged">
            <Lock size={22} /> {checks.originalUnchanged === false ? '原图哈希异常' : '原图不变'}
          </span>
        </div>

        {!artifactId && (
          <div className="col" style={{ paddingTop: 18 }} data-testid="write-form">
            <h2 className="section-title">写入隐式标识（GB 45438-2025 附录 E，载体 XMP TC260:AIGC）</h2>
            <div className="form-grid" style={{ gridTemplateColumns: '170px 1fr' }}>
              <label htmlFor="m-src">写入来源</label>
              <select id="m-src" className="input select" value={srcSel} onChange={(e) => setSrcSel(e.target.value)}>
                <option value="work">原图 {work.originalName}（另存新副本）</option>
                {sources.map((a) => <option key={a.id} value={a.id}>补标副本 {a.filename}</option>)}
                {labelled.map((a) => <option key={a.id} value={a.id}>已含隐式标识 {a.filename}（再次写入会被拒绝）</option>)}
              </select>
              <label htmlFor="m-label">Label</label>
              <select id="m-label" className="input select" value={form.Label} onChange={(e) => setForm({ ...form, Label: e.target.value })}>
                <option value="1">1 · 属于人工智能生成合成内容</option><option value="2">2 · 可能为</option><option value="3">3 · 疑似为</option>
              </select>
              <label htmlFor="m-cp">ContentProducer</label>
              <input id="m-cp" className="input mono" value={form.ContentProducer} onChange={(e) => setForm({ ...form, ContentProducer: e.target.value })} placeholder="服务提供者编码（ASCII，无空格）" data-testid="producer" />
              <label htmlFor="m-pid">ProduceID</label>
              <input id="m-pid" className="input mono" value={form.ProduceID} onChange={(e) => setForm({ ...form, ProduceID: e.target.value })} data-testid="produce-id" />
              <label htmlFor="m-r1">ReservedCode1</label>
              <input id="m-r1" className="input mono" value={form.ReservedCode1} onChange={(e) => setForm({ ...form, ReservedCode1: e.target.value })} placeholder="可空" />
              <span>传播方要素</span>
              <div className="col" style={{ gap: 4 }} data-testid="propagation-note">
                <span className="mono">ContentPropagator = {form.ContentProducer || '（随 ContentProducer）'}　·　PropagateID = {form.ProduceID || '（随 ProduceID）'}</span>
                <span className="muted" style={{ fontSize: 14 }}>将同时写为传播方：GB 45438-2025 第 6.1 条要求 5 个要素齐全，附录 E b) 注 1 规定生成方首次写入时，传播方要素与生成方一致、传播编号与制作编号一致。本工具只做首次写入，取值只来自上面你填写的两项，不另行生成或虚构传播方。</span>
              </div>
            </div>
            <div className="alert warn"><ShieldAlert size={20} /><span className="grow">本工具未接入任何服务提供者凭据或编码登记系统：ContentProducer 由你填写、不会被核验，写入结果只证明“格式写入并可读回”，<b>不构成合规结论</b>。请勿填写他人的提供者编码或虚构背书。</span></div>
            <label className="checkline"><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} data-testid="meta-rights" /> 我确认对该作品有写入元数据的权利或授权</label>
            <div className="row">
              <input className="input grow" placeholder="授权依据" value={basis} onChange={(e) => setBasis(e.target.value)} aria-label="授权依据" data-testid="meta-basis" />
              <input className="input" style={{ maxWidth: 220 }} placeholder="操作人" value={operator} onChange={(e) => setOperator(e.target.value)} aria-label="操作人" data-testid="meta-operator" />
            </div>
            <div className="row">
              <button className="btn big primary" onClick={write} disabled={busy} data-testid="write-copy">{busy ? <Loader2 className="spin" /> : <Check size={24} />} 写入副本并读回</button>
              <button className="btn" onClick={readSource}><FileSearch size={20} /> 先读取来源现有元数据</button>
            </div>
            {readInfo && (
              <div className={`alert ${readInfo.hasLabel ? 'warn' : 'info'}`} data-testid="read-info">
                <span className="grow">
                  {readInfo.hasLabel ? `来源已含 ${readInfo.independent.labelCount} 处隐式标识：本工具不会覆盖或改写，写入将被拒绝。` : '来源未发现隐式标识。'}
                  独立读取器：{readInfo.independent.reader}，共 {readInfo.independent.tagCount} 个标签，{readInfo.independent.elapsedMs} ms。
                  {readInfo.independent.labels.map((l: any) => <div key={l.tag} className="mono" style={{ fontSize: 12 }}>{l.tag} = {l.raw}</div>)}
                </span>
              </div>
            )}
          </div>
        )}

        {artifactId && (
          <>
            <div className="stepper" aria-label="读回步骤">
              <div className={`step ${artifact ? '' : 'pending'}`}><span className="dot ok"><Check size={22} strokeWidth={3} /></span> 写入副本</div>
              <span className="step-line"><Fx variant="flow" active={busy} /></span>
              <div className={`step ${rb?.fileSha256 ? '' : rb?.status === 'error' ? 'error' : 'pending'}`}><span className="dot ok">{rb?.status === 'error' ? <X size={22} /> : <Check size={22} strokeWidth={3} />}</span> 重新打开副本</div>
              <span className="step-line"><Fx variant="flow" active={busy} /></span>
              <div className={`step ${rb?.status === 'match' ? '' : rb ? 'error' : 'pending'}`}><span className="dot ok">{rb && rb.status !== 'match' ? <X size={22} /> : <Check size={22} strokeWidth={3} />}</span> 读取元数据</div>
            </div>
            {rb?.status === 'error' && <div className="alert error" role="alert">读回失败：{rb.errorMessage}（{rb.errorCode}）</div>}
            {rb && (
              <table className="data-table readback-table" data-testid="readback-table">
                <thead><tr><th>元数据字段</th><th>写入值</th><th>读回值</th><th>比对结果</th></tr></thead>
                <tbody>
                  {rb.rows.map((r) => (
                    <tr key={r.field} data-testid="readback-row" data-status={r.status}>
                      <td title={FIELD_HELP[r.field]}>{r.field}</td>
                      <td>{r.expected || <span className="muted">（空）</span>}{filledFrom[r.field] && <div className="muted" style={{ fontSize: 13, fontFamily: 'var(--font)' }} data-testid="filled-note">按附录 E 注 1 取自 <span className="mono">{filledFrom[r.field]}</span></div>}</td>
                      <td>{r.actual === null ? <span className="muted">未读到</span> : r.actual || <span className="muted">（空）</span>}</td>
                      <td className="res">{r.status === 'match' ? <span className="status"><span className="dot ok"><Check size={16} strokeWidth={3} /></span>一致</span> : <span className="status"><span className="dot err"><X size={16} /></span>{r.status === 'missing' ? '缺失' : '不一致'}{r.reason ? `：${r.reason}` : ''}</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {rb && (
              <div className="grid-2" style={{ marginTop: 16 }}>
                <ul className="col" style={{ margin: 0, paddingLeft: 18, gap: 6, fontSize: 15 }} data-testid="checks">
                  <li>独立读取器：{rb.readerVersion}（单独 Perl 进程，重新打开已关闭的副本文件），{rb.elapsedMs} ms，{fmtTime(rb.createdAt)}</li>
                  <li>载体：{(checks.carrierTags || []).join('、') || '—'}；文件内隐式标识份数 {checks.labelCount ?? '—'}（应为 1）</li>
                  <li>其他元数据保持：{checks.preserved ? `是（来源 ${checks.sourceTagCount} 个标签无删改）` : `否，删除 ${checks.removed?.length || 0}，改变 ${checks.changed?.length || 0}`}</li>
                  <li>像素数据：{checks.pixelStreamIdentical && checks.decodedPixelsIdentical ? '压缩流与解码像素均与来源一致' : '与来源不一致'}</li>
                  <li>原图 SHA-256 前后：{checks.originalUnchanged ? '一致' : '不一致'}</li>
                  {checks.notes?.length > 0 && <li>备注：{checks.notes.join('；')}</li>}
                </ul>
                <div className="alert warn"><AlertTriangle size={20} /><span className="grow">合规状态：<b>未核验</b>。{(artifact?.params?.compliance?.reasons || []).join('；')}</span></div>
              </div>
            )}
            <div className="row" style={{ marginTop: 18, borderTop: '1px solid var(--line)', paddingTop: 18 }}>
              <span className="status" style={{ fontSize: 24, fontWeight: 800 }} data-testid="match-summary">
                <span className={`dot ${rb?.status === 'match' ? 'ok' : 'err'}`} style={{ width: 38, height: 38 }}>{rb?.status === 'match' ? <Check size={22} strokeWidth={3} /> : <X size={22} />}</span>
                字段 {matched}/{rb?.rows.length || 7} 一致
              </span>
              <span className="grow" />
              <button className="btn big" onClick={reverify} disabled={busy} data-testid="reverify">{busy ? <Loader2 className="spin" /> : <RefreshCw size={24} />} 重新读回</button>
              {artifact && <button className="btn big" onClick={() => downloadFile(artifact.downloadUrl.replace('/api/v1', ''), artifact.filename).catch((e) => toast(errText(e), 'error'))} data-testid="download-copy"><Download size={24} /> 下载副本</button>}
              <button className="btn big primary" onClick={() => nav(`/archive?work=${work.id}`)}><FolderOpen size={24} /> 查看档案</button>
            </div>
          </>
        )}
        {arts.filter((a) => a.kind === 'metadata_copy').length > 0 && (
          <details style={{ marginTop: 16 }}>
            <summary>本作品的全部副本（{arts.length}）</summary>
            <ul>{arts.map((a) => <li key={a.id}>{a.kind === 'metadata_copy' ? <Link to={`/works/${work.id}/readback?artifact=${a.id}`}>{a.filename}</Link> : a.filename} · {a.kind === 'metadata_copy' ? '隐式标识副本' : '显式补标副本'} · {fmtTime(a.createdAt)}</li>)}</ul>
            {artifactId && <Link to={`/works/${work.id}/readback`}>再写一份（从原图或补标副本）</Link>}
          </details>
        )}
        <FootNote />
      </section>
    </>
  )
}
