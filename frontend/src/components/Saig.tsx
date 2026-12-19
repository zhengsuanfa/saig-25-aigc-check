import { useCallback, useEffect, useRef, useState } from 'react'
import { Bot, CloudUpload, Loader2, MessageSquarePlus, ShieldAlert, Sparkles, X } from 'lucide-react'
import { api, ApiError, errText, type AssistResult, type Consent, type LlmStatus, type OpinionList, type PingResult, type Role } from '../api'
import { fmtTime, useToast } from '../hooks'

const STATE_CLASS: Record<string, string> = { available: 'green', not_configured: 'grey', upstream_error: 'red', configured: 'amber' }

/** Live SAIG state from our own backend (never the key). probe=true asks the backend for an unbilled GET /models check. */
export function useLlmStatus(probe = false, role?: Role | 'public') {
  const [st, setSt] = useState<LlmStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = useCallback(async (p = probe) => {
    try { setSt(await api<LlmStatus>(`/llm/status${p ? '?probe=true' : ''}`, { role })); setErr(null) } catch (e) { setErr(errText(e)) }
  }, [probe, role])
  useEffect(() => { load() }, [load])
  return { st, err, reload: load }
}

export function LlmBadge({ st }: { st: LlmStatus | null }) {
  if (!st) return <span className="badge grey sm">查询中</span>
  return <span className={`badge sm ${STATE_CLASS[st.state] || 'grey'}`} data-testid="llm-state" data-state={st.state}>SAIG · {st.label}</span>
}

/** Explicit, per-call confirmation for anything that leaves the machine and costs money. */
export function ConsentDialog({ title, what, host, calls, onConfirm, onClose }: {
  title: string; what: string; host: string | null; calls: number; onConfirm: (c: Consent) => void; onClose: () => void
}) {
  const [upload, setUpload] = useState(false)
  const [cost, setCost] = useState(false)
  const firstRef = useRef<HTMLInputElement>(null)
  const closeFn = useRef(onClose)
  closeFn.current = onClose
  useEffect(() => {
    firstRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && closeFn.current()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-labelledby="consent-title" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" data-testid="consent-dialog">
        <div className="row"><h2 id="consent-title">{title}</h2><span className="grow" /><button className="icon-btn" style={{ width: 40, height: 40 }} aria-label="关闭" onClick={onClose}><X size={20} /></button></div>
        <div className="alert warn"><CloudUpload size={20} aria-hidden /><span className="grow">
          将发送：<b>{what}</b><br />接收方：外部 SAIG 大模型网关 <span className="mono">{host || '（未配置）'}</span><br />
          费用：按调用计费，本次约 <b>{calls}</b> 次调用。默认本地处理；不确认就不会发送任何内容。
        </span></div>
        <label className="check-row"><input ref={firstRef} type="checkbox" checked={upload} onChange={(e) => setUpload(e.target.checked)} data-testid="consent-upload" /> 我确认把上述内容上传到外部服务</label>
        <label className="check-row"><input type="checkbox" checked={cost} onChange={(e) => setCost(e.target.checked)} data-testid="consent-cost" /> 我知晓本次调用计费</label>
        <p className="muted" style={{ fontSize: 14 }}>模型输出只作人工复核参考，单独记录来源，不覆盖本地 OCR 结论；登记和检测不是法律意见。</p>
        <div className="row"><span className="grow" />
          <button className="btn" onClick={onClose}>取消</button>
          <button className="btn primary" disabled={!(upload && cost)} onClick={() => onConfirm({ externalUpload: true, cost: true })} data-testid="consent-confirm">确认并发送</button>
        </div>
      </div>
    </div>
  )
}

function ErrorLine({ e }: { e: unknown }) {
  const code = e instanceof ApiError ? e.code : ''
  return <div className="alert error" role="alert" data-testid="saig-error"><ShieldAlert size={18} aria-hidden /><span className="grow">{errText(e)}{code ? <span className="mono">（{code}）</span> : null}</span></div>
}

/** SAIG second opinion for one work: default off, only for pending/low-confidence works, explicit consent each time. */
export function SecondOpinionPanel({ workId, workName, onChanged }: { workId: string; workName: string; onChanged?: () => void }) {
  const toast = useToast()
  const [list, setList] = useState<OpinionList | null>(null)
  const [ask, setAsk] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const load = useCallback(async () => {
    try { setList(await api<OpinionList>(`/second-opinions?workId=${encodeURIComponent(workId)}`)) } catch (e) { setErr(e) }
  }, [workId])
  useEffect(() => { load() }, [load])

  const toggle = async (enabled: boolean) => {
    try { await api('/settings/second-opinion', { method: 'PUT', body: { enabled } }); await load() } catch (e) { toast(errText(e), 'error') }
  }
  const send = async (consent: Consent) => {
    setAsk(false); setBusy(true); setErr(null)
    try {
      await api('/second-opinions', { body: { workId, consent }, timeoutMs: 120_000 })
      toast('已取得 SAIG 第二意见（仅供参考）')
      onChanged?.()
    } catch (e) { setErr(e) } finally { setBusy(false); load() }
  }
  if (!list) return null
  const latest = list.items[0]
  const el = list.eligibility
  return (
    <section className="saig-panel" aria-labelledby="so-title" data-testid="second-opinion-panel">
      <div className="row">
        <Bot size={22} aria-hidden /><h3 id="so-title">SAIG 第二意见（外部大模型，仅供参考）</h3><span className="grow" />
        <label className="check-row" style={{ margin: 0 }}><input type="checkbox" checked={list.enabled} disabled={!list.configured} onChange={(e) => toggle(e.target.checked)} data-testid="so-enable" /> 本工作区启用</label>
      </div>
      {!list.configured && <div className="muted">SAIG 未配置：本功能不可用，检测仍全部在本地完成。</div>}
      {list.configured && !list.enabled && <div className="muted">默认关闭。开启后，可把待复核或低置信度的作品逐张送外部视觉模型看一遍，结果单独记录，不改变本地结论。</div>}
      {list.configured && list.enabled && (
        <div className="row">
          <span className="muted grow">{el?.eligible ? `可送复核：${el.reason}` : `不可送：${el?.reason || '—'}`}</span>
          <button className="btn" disabled={!el?.eligible || busy} onClick={() => setAsk(true)} data-testid="send-to-saig">
            {busy ? <Loader2 className="spin" size={18} /> : <CloudUpload size={18} />} 发送到 SAIG 复核
          </button>
        </div>
      )}
      {!!err && <ErrorLine e={err} />}
      {latest && (
        <div className={`saig-result ${latest.status}`} data-testid="second-opinion-result" data-status={latest.status}>
          {latest.status === 'ok' && latest.result ? (
            <>
              <div className="row"><b>{latest.result.hasVisibleLabel ? '模型认为可见显式标识' : '模型未看到显式标识'}</b>
                {latest.result.labels.map((l, i) => <span key={i} className="badge sm blue">“{l.text}” · {l.location} · {(l.confidence * 100).toFixed(0)}%</span>)}</div>
              <div>{latest.result.explanation}</div>
              {latest.result.meta.guardDropped.length > 0 && <div className="muted">已拦截 {latest.result.meta.guardDropped.length} 句越界内容（法律结论、提供者身份或去除标识类表述）。</div>}
              <div className="muted mono" style={{ fontSize: 13 }}>来源 {latest.result.meta.source} · {latest.result.meta.latencyMs} ms · 修复 {latest.result.meta.repairs} 次 · 上游 requestId {latest.result.meta.upstreamRequestId || '—'} · 发送 {latest.sentBytes} 字节（SHA-256 {latest.sentSha256?.slice(0, 12)}…）· {fmtTime(latest.createdAt)}</div>
              <div className="muted" style={{ fontSize: 13 }}>{latest.note}</div>
            </>
          ) : latest.status === 'failed' ? (
            <div>第二意见失败：{latest.error?.message || latest.errorCode}（{latest.errorCode}）。本地结论不受影响，可稍后重试。</div>
          ) : <div><Loader2 className="spin" size={16} /> 进行中…</div>}
        </div>
      )}
      {ask && <ConsentDialog title="发送到 SAIG 复核" what={`作品「${workName}」的图像像素（服务端重新编码，不含文件名、元数据与登记信息）`} host={list.host} calls={1} onConfirm={send} onClose={() => setAsk(false)} />}
    </section>
  )
}

/** Text assist (review note or source summary): text only, explicit consent, guarded output, follow-up questions. */
export function AssistPanel({ workId, kind, title, what }: { workId: string; kind: 'review_note' | 'source_summary'; title: string; what: string }) {
  const { st } = useLlmStatus(false)
  const [turns, setTurns] = useState<AssistResult[]>([])
  const [q, setQ] = useState('')
  const [ask, setAsk] = useState<null | 'new' | 'follow'>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  useEffect(() => { setTurns([]); setErr(null); setQ('') }, [workId, kind])
  const path = kind === 'review_note' ? '/assist/review-note' : '/assist/source-summary'
  const run = async (consent: Consent) => {
    const follow = ask === 'follow' && turns.length > 0
    setAsk(null); setBusy(true); setErr(null)
    try {
      const r = await api<AssistResult>(path, { body: { workId, consent, threadId: follow ? turns[turns.length - 1].threadId : undefined, question: follow ? q.trim() : undefined }, timeoutMs: 120_000 })
      setTurns((t) => (follow ? [...t, r] : [r]))
      setQ('')
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const configured = st ? st.state !== 'not_configured' : false
  const last = turns[turns.length - 1]
  return (
    <section className="saig-panel" aria-label={title} data-testid={`assist-${kind}`}>
      <div className="row">
        <Sparkles size={20} aria-hidden /><h3>{title}</h3><span className="grow" /><LlmBadge st={st} />
        <button className="btn sm" disabled={!configured || busy} onClick={() => setAsk('new')} data-testid={`assist-${kind}-run`}>
          {busy && !last ? <Loader2 className="spin" size={16} /> : <Bot size={16} />} {turns.length ? '重新生成' : '用 SAIG 生成说明'}
        </button>
      </div>
      {!configured && st && <div className="muted">SAIG 未配置，说明文字不可用；不影响检测与登记。</div>}
      {!!err && <ErrorLine e={err} />}
      {turns.map((t) => (
        <div key={t.turn} className="saig-result ok" data-testid="assist-turn">
          {t.question && <div className="muted">追问：{t.question}</div>}
          <div>{t.result.summary}</div>
          {t.result.points.length > 0 && <ul>{t.result.points.map((p, i) => <li key={i}>{p}</li>)}</ul>}
          {t.result.uncertainties.length > 0 && <div className="muted">不确定：{t.result.uncertainties.join('；')}</div>}
          {t.guardDropped.length > 0 && <div className="muted" data-testid="guard-dropped">已拦截 {t.guardDropped.length} 句越界内容（法律结论、提供者身份或去除标识类表述）。</div>}
          <div className="muted mono" style={{ fontSize: 13 }}>{t.source} · 第 {t.turn}/{t.maxTurns} 轮 · {t.latencyMs} ms · 上游 requestId {t.upstreamRequestId || '—'}</div>
        </div>
      ))}
      {last && <div className="muted" style={{ fontSize: 13 }} data-testid="assist-disclaimer">{last.disclaimer}</div>}
      {last && last.turn < last.maxTurns && (
        <div className="row">
          <input className="input grow" value={q} onChange={(e) => setQ(e.target.value)} maxLength={300} placeholder="追问（如：复核时该重点看哪里？）" aria-label="追问内容" />
          <button className="btn sm" disabled={!q.trim() || busy} onClick={() => setAsk('follow')}><MessageSquarePlus size={16} /> 追问</button>
        </div>
      )}
      {ask && <ConsentDialog title={title} what={what} host={st?.host || null} calls={1} onConfirm={run} onClose={() => setAsk(null)} />}
    </section>
  )
}

/** Judge page: state card plus the real chain test (browser → our backend → SAIG). */
export function SaigJudgeCard() {
  const { st, err, reload } = useLlmStatus(true, 'judge')
  const [ping, setPing] = useState<PingResult | null>(null)
  const [pErr, setPErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [ask, setAsk] = useState(false)
  const run = async (consent: Consent) => {
    setAsk(false); setBusy(true); setPErr(null)
    try { setPing(await api<PingResult>('/llm/ping', { body: { consent }, role: 'judge', timeoutMs: 90_000 })) } catch (e) { setPErr(e) } finally { setBusy(false); reload(false) }
  }
  return (
    <div className="saig-panel" data-testid="saig-judge-card">
      <div className="row"><Bot size={22} aria-hidden /><h3>SAIG 大模型（可选外部能力）</h3><span className="grow" /><LlmBadge st={st} /></div>
      {err && <div className="alert error">{err}</div>}
      {st && (
        <div className="muted" style={{ fontSize: 14 }}>
          网关 <span className="mono">{st.host || '未配置'}</span> · 文本模型 <span className="mono">{st.textModel || '—'}</span> · 视觉模型 <span className="mono">{st.visionModel || '—'}</span>
          {st.probe && <> · 不计费检查 {st.probe.ok ? '通过' : `失败（${st.probe.errorCode || ''}）`} {fmtTime(st.probe.checkedAt)}</>}
          {st.lastCall && <> · 最近调用 {st.lastCall.purpose} {st.lastCall.status === 'ok' ? '成功' : `失败 ${st.lastCall.errorCode}`} {fmtTime(st.lastCall.createdAt)}</>}
        </div>
      )}
      <div className="muted" style={{ fontSize: 14 }}>盲测默认只用本地检测；第二意见、说明文字都需逐次确认上传与计费，结果单独记录、单独计分。</div>
      <div className="row">
        <button className="btn sm" disabled={busy || !st || st.state === 'not_configured'} onClick={() => setAsk(true)} data-testid="saig-ping">
          {busy ? <Loader2 className="spin" size={16} /> : <Bot size={16} />} SAIG 联通测试
        </button>
        {ping && <span data-testid="saig-ping-result" data-ok={String(ping.ok)}>发送“{ping.sent}” → 回复 <b>“{ping.reply}”</b> · {ping.model} · {ping.latencyMs} ms · 上游 requestId <span className="mono">{ping.upstreamRequestId || '—'}</span> · 本机 requestId <span className="mono">{ping.requestId}</span></span>}
      </div>
      {!!pErr && <ErrorLine e={pErr} />}
      {ask && <ConsentDialog title="SAIG 联通测试" what="一句固定测试文字“只回复 SAIG OK”" host={st?.host || null} calls={1} onConfirm={run} onClose={() => setAsk(false)} />}
    </div>
  )
}
