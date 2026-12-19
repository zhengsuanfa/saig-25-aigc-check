import { Check, Minus, AlertTriangle, X, Loader2 } from 'lucide-react'
import type { Work } from '../api'

export function ExplicitStatus({ status }: { status: string }) {
  const map: Record<string, [string, string, JSX.Element]> = {
    detected: ['ok', '已检出', <Check size={16} strokeWidth={3} />],
    confirmed_present: ['ok', '已检出', <Check size={16} strokeWidth={3} />],
    not_detected: ['none', '未检出', <Minus size={16} strokeWidth={3} />],
    confirmed_absent: ['none', '未检出', <Minus size={16} strokeWidth={3} />],
    review: ['warn', '待复核', <AlertTriangle size={14} strokeWidth={3} />],
    failed: ['err', '处理失败', <X size={16} strokeWidth={3} />],
    cancelled: ['none', '已取消', <Minus size={16} strokeWidth={3} />],
    queued: ['busy', '排队中', <Loader2 size={16} className="spin" />],
    processing: ['busy', '检测中', <Loader2 size={16} className="spin" />],
  }
  const [cls, text, icon] = map[status] || ['none', status, <Minus size={16} />]
  return <span className="status" data-status={status}><span className={`dot ${cls}`} aria-hidden>{icon}</span>{text}</span>
}

export function ImplicitStatus({ work }: { work: Work }) {
  const imp = work.implicit || {}
  if (imp.error) return <span className="status"><span className="dot err" aria-hidden><X size={16} /></span>读取失败</span>
  if (imp.hasLabel) return <span className="status" data-implicit="yes"><span className="dot ok" aria-hidden><Check size={16} strokeWidth={3} /></span>已读取</span>
  if (work.format === 'webp') return <span className="status"><span className="dot none" aria-hidden><Minus size={16} /></span>不支持</span>
  return <span className="status" data-implicit="no"><span className="dot none" aria-hidden><Minus size={16} strokeWidth={3} /></span>未检出</span>
}

export function ReviewBadge({ work }: { work: Work }) {
  const s = work.explicitStatus
  if (work.review) {
    if (work.review.decision === 'uncertain') return <span className="badge amber">待复核</span>
    return <span className="badge green">已复核</span>
  }
  if (s === 'review') return <span className="badge amber">待复核</span>
  if (s === 'failed') return <span className="badge red">需重试</span>
  if (s === 'queued' || s === 'processing') return <span className="badge grey">检测中</span>
  return <span className="badge grey">未复核</span>
}

export function VerdictBadge({ verdict }: { verdict: string }) {
  const text: Record<string, string> = { pass: '通过', fail: '未通过', blocked: '阻塞', needs_review: '待人工判断', untested: '未测' }
  return <span className={`badge sm verdict-${verdict}`}>{text[verdict] || verdict}</span>
}
