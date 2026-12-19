import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Printer, ArrowLeft } from 'lucide-react'
import { apiBlob, errText, storedSession } from '../api'
import { fmtTime } from '../hooks'
import { VerdictBadge } from '../components/Status'

export default function JudgeReport() {
  const [rep, setRep] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    if (!storedSession('judge')) { setErr('当前浏览器没有评委演示会话，请先在评委页创建演示空间并执行用例'); return }
    apiBlob('/judge/report?format=json', { role: 'judge' })
      .then(async ({ blob }) => setRep(JSON.parse(await blob.text())))
      .catch((e) => setErr(errText(e)))
  }, [])
  return (
    <div className="judge">
      <div className="row no-print" style={{ marginBottom: 14 }}>
        <Link className="btn sm" to="/judge"><ArrowLeft size={16} /> 返回评委页</Link>
        <button className="btn sm primary" onClick={() => window.print()}><Printer size={16} /> 打印 / 存为 PDF</button>
      </div>
      {err && <div className="alert error" role="alert">{err}</div>}
      {rep && (
        <div className="card" data-testid="printable-report">
          <h1 style={{ marginTop: 0, color: 'var(--green-900)' }}>印核 · SAIG {rep.caseNo} 实测报告</h1>
          <div className="alert warn"><b>{rep.headerNote}</b>。结果来自本机真实执行（{rep.environment.mode}）。</div>
          <p className="muted">环境 {rep.environment.env} · API v{rep.environment.apiVersion} · 提交 {rep.environment.commit || '—'} · 演示空间 {rep.environment.demoCode} · 生成于 {fmtTime(rep.environment.generatedAt)}</p>
          <p>通过 {rep.summary.pass} · 未通过 {rep.summary.fail} · 阻塞 {rep.summary.blocked} · 待人工 {rep.summary.needs_review} · 未测 {rep.summary.untested}</p>
          {rep.blindScores?.[0] && (
            <p>盲测评分（最近一次）：机器预测 {rep.blindScores[0].report.machine.correct}/{rep.blindScores[0].report.machine.denominator}，人工纠正后 {rep.blindScores[0].report.human.correct}/{rep.blindScores[0].report.human.denominator}；答案来源 {rep.blindScores[0].answerSource}</p>
          )}
          <table className="data-table">
            <thead><tr><th>用例</th><th>输入</th><th>预期</th><th>判定</th><th>依据</th><th>时间 / 耗时</th><th>证据</th></tr></thead>
            <tbody>{rep.cases.map((c: any) => (
              <tr key={c.id}><td>{c.id}<br /><span className="muted">{c.tag}</span></td><td>{c.input}</td><td>{c.expected}</td>
                <td><VerdictBadge verdict={c.latestRun?.verdict || 'untested'} /></td><td>{c.latestRun?.basis || '未测'}</td>
                <td>{c.latestRun ? `${fmtTime(c.latestRun.startedAt)} / ${c.latestRun.durationMs} ms` : '—'}</td>
                <td className="mono" style={{ fontSize: 11 }}>{(c.latestRun?.evidence?.artifacts || []).map((a: any) => a.url).join(' ') || (c.latestRun ? `${c.latestRun.evidence.requests.length} 个请求` : '')}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </div>
  )
}
