// Configurable API client. All business rules live in the backend; this file only
// moves bytes and JSON, attaches the session token, and normalises errors.

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, '') || ''
const PREFIX = `${API_BASE}/api/v1`
const DEFAULT_TIMEOUT_MS = 30_000

/** Static demo build (VITE_STATIC_DEMO=1, used only for the public Netlify copy): no backend at all.
 *  GET requests are answered from snapshots exported from a real local run (/demo/manifest.json);
 *  every write, upload or model call is refused with an explicit "run it locally" error, never faked. */
export const STATIC_DEMO = import.meta.env.VITE_STATIC_DEMO === '1'
export const STATIC_DEMO_NOTICE = '线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）'
const STATIC_UNAVAILABLE = '演示版不可用：线上静态演示版不接收上传、不写入、不调用模型，请本地运行（见 README）'
/** POSTs that only render a preview (no write) and were captured with their exact request body. */
const STATIC_REPLAYABLE_POST = ['/authorized-copies/preview']
interface StaticEntry { file: string; status: number; headers: Record<string, string> }
let staticManifest: Promise<{ generatedAt: string; sourceCommit: string; entries: Record<string, StaticEntry> }> | null = null
export function staticKey(method: string, path: string, body?: string) {
  // FNV-1a over the request body, so a replayable preview POST matches only the exact captured request
  let h = 0x811c9dc5
  for (const ch of body || '') { h ^= ch.codePointAt(0)!; h = Math.imul(h, 0x01000193) >>> 0 }
  return `${method} ${path}${body ? ` #${h.toString(16)}` : ''}`
}
async function staticRequest(path: string, method: string, body: string | undefined): Promise<Response> {
  const replayable = method === 'POST' && STATIC_REPLAYABLE_POST.some((p) => path.startsWith(p))
  if (method !== 'GET' && !replayable) throw new ApiError('STATIC_DEMO', STATIC_UNAVAILABLE, 403)
  staticManifest ??= fetch('/demo/manifest.json').then((r) => r.json())
  const m = await staticManifest
  const e = m.entries[staticKey(method, path, replayable ? body : undefined)]
  if (!e) throw new ApiError('STATIC_DEMO', replayable ? '演示版只预置了默认设置的补标预览；调整位置、字号等请本地运行（见 README）' : '静态演示版没有预置这项数据，完整功能请本地运行（见 README）', 404)
  const r = await fetch('/demo/' + e.file)
  return new Response(await r.blob(), { status: e.status, headers: e.headers })
}

export type Role = 'operator' | 'judge'

export class ApiError extends Error {
  code: string
  status: number
  requestId?: string
  details: Record<string, unknown>
  constructor(code: string, message: string, status: number, requestId?: string, details: Record<string, unknown> = {}) {
    super(message)
    this.code = code
    this.status = status
    this.requestId = requestId
    this.details = details
  }
}

const KEY = (role: Role) => `yinhe.session.${role}`

export interface SessionInfo {
  token: string
  role: Role
  workspaceId: string
  workspaceName: string
  workspaceKind: string
  demoCode?: string | null
}

export function storedSession(role: Role): SessionInfo | null {
  if (STATIC_DEMO) return { token: 'static-demo', role, workspaceId: 'static-demo', workspaceName: role === 'judge' ? '评委演示（预置数据）' : '静态演示（预置数据）', workspaceKind: role === 'judge' ? 'demo' : 'operator', demoCode: role === 'judge' ? 'STATIC' : null }
  try {
    const raw = localStorage.getItem(KEY(role))
    return raw ? (JSON.parse(raw) as SessionInfo) : null
  } catch {
    return null
  }
}

export function saveSession(s: SessionInfo | null, role: Role) {
  if (s) localStorage.setItem(KEY(role), JSON.stringify(s))
  else localStorage.removeItem(KEY(role))
}

/** Which session the product shell uses: the judge demo space when ?space=demo, else the operator workspace. */
export function activeRole(): Role {
  const p = new URLSearchParams(window.location.search)
  if (p.get('space') === 'demo') {
    sessionStorage.setItem('yinhe.activeRole', 'judge')
    return 'judge'
  }
  if (p.get('space') === 'product') {
    sessionStorage.setItem('yinhe.activeRole', 'operator')
    return 'operator'
  }
  return sessionStorage.getItem('yinhe.activeRole') === 'judge' ? 'judge' : 'operator'
}

export function setActiveRole(role: Role) {
  sessionStorage.setItem('yinhe.activeRole', role)
}

interface ReqOpts {
  method?: string
  body?: unknown
  form?: FormData
  role?: Role | 'public'
  timeoutMs?: number
  signal?: AbortSignal
  headers?: Record<string, string>
  raw?: boolean
}

async function request(path: string, opts: ReqOpts = {}): Promise<Response> {
  const role = opts.role ?? activeRole()
  const headers: Record<string, string> = { ...(opts.headers || {}) }
  if (role !== 'public') {
    const s = storedSession(role)
    if (s) headers.Authorization = `Bearer ${s.token}`
  }
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  if (STATIC_DEMO) return staticRequest(path, opts.method || (body ? 'POST' : 'GET'), typeof body === 'string' ? body : undefined)
  const ctrl = new AbortController()
  const timeout = setTimeout(() => ctrl.abort(new DOMException('timeout', 'TimeoutError')), opts.timeoutMs ?? DEFAULT_TIMEOUT_MS)
  const onAbort = () => ctrl.abort(opts.signal?.reason)
  opts.signal?.addEventListener('abort', onAbort)
  let resp: Response
  try {
    resp = await fetch(PREFIX + path, { method: opts.method || (body ? 'POST' : 'GET'), headers, body, signal: ctrl.signal })
  } catch (e) {
    const err = e as Error
    if (opts.signal?.aborted) throw new ApiError('CANCELLED', '已取消', 0)
    if (err.name === 'TimeoutError' || ctrl.signal.reason instanceof DOMException) throw new ApiError('TIMEOUT', '请求超时，请检查后端是否运行后重试', 0)
    throw new ApiError('NETWORK', '无法连接后端服务（网络错误），请确认 API 已启动后重试', 0)
  } finally {
    clearTimeout(timeout)
    opts.signal?.removeEventListener('abort', onAbort)
  }
  if (!resp.ok) {
    let payload: { error?: { code: string; message: string; requestId?: string; details?: Record<string, unknown> } } = {}
    try {
      payload = await resp.json()
    } catch {
      /* non-JSON error */
    }
    const e = payload.error
    throw new ApiError(e?.code || `HTTP_${resp.status}`, e?.message || resp.statusText, resp.status, e?.requestId || resp.headers.get('x-request-id') || undefined, e?.details || {})
  }
  return resp
}

export async function api<T>(path: string, opts: ReqOpts = {}): Promise<T> {
  const r = await request(path, opts)
  return (await r.json()) as T
}

export async function apiBlob(path: string, opts: ReqOpts = {}): Promise<{ blob: Blob; filename: string | null; sha256: string | null; headers: Headers }> {
  const r = await request(path, opts)
  const cd = r.headers.get('content-disposition') || ''
  const m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="([^"]+)"/i.exec(cd)
  return { blob: await r.blob(), filename: m ? decodeURIComponent(m[1]) : null, sha256: r.headers.get('x-content-sha256'), headers: r.headers }
}

export async function downloadFile(path: string, fallbackName: string, role?: Role | 'public') {
  const { blob, filename } = await apiBlob(path, { role })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return filename || fallbackName
}

export async function ensureSession(role: Role, name?: string): Promise<SessionInfo> {
  if (STATIC_DEMO) return storedSession(role)!
  const existing = storedSession(role)
  if (existing) {
    try {
      const me = await api<{ role: string; workspaceId: string; workspaceName: string; demoCode?: string }>('/sessions/me', { role })
      if (me.role === role) return { ...existing, workspaceName: me.workspaceName, demoCode: me.demoCode }
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) throw e
    }
  }
  const s = await api<SessionInfo>('/sessions', { role: 'public', body: { role, name: name || '' } })
  saveSession(s, role)
  return s
}

// ---------------- types (mirror backend responses) ----------------

export interface BBox { x: number; y: number; w: number; h: number }
export interface Candidate { text: string; phrase: string; kind: 'strong' | 'weak'; ocr_conf: number; confidence: number; bbox: BBox; location: string; passes: string[]; reason: string }
export interface Detection {
  id: string; workId: string; status: 'detected' | 'review' | 'not_detected'; location: string | null; topConfidence: number | null
  reason: string; candidates: Candidate[]; passes: { name: string; lines: number; ms: number }[]; elapsedMs: number; engineVersion: string; createdAt: string
  lines?: { text: string; conf: number; pass: string; bbox: BBox }[]
}
export interface Review { id: string; decision: 'present' | 'absent' | 'uncertain'; bbox: BBox | null; text: string | null; location: string | null; reviewer: string; note: string | null; createdAt: string }
export interface Job { id: string; status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'; attempts: number; maxAttempts: number; errorCode: string | null; errorMessage: string | null; nextRunAt: string; batchId: string | null }
export interface Work {
  id: string; code: string; originalName: string; sha256: string; mime: string; format: string; width: number; height: number; sizeBytes: number
  createdAt: string; explicitStatus: string; detection: Detection | null; review: Review | null; job: Job | null
  implicit: { hasLabel?: boolean; labelCount?: number; aigcXmp?: { fields: Record<string, string> | null }[]; format?: string; error?: string }
  source: { id: string; sourceCategory: string; registrant: string; registeredOn: string } | null; artifactCount: number; fileUrl: string
  detections?: Detection[]; reviews?: Review[]
}
export interface Batch {
  id: string; name: string; kind: string; status: string; createdAt: string
  items: { id: string; uploadName: string; outcome: 'created' | 'duplicate' | 'rejected'; workId: string | null; errorCode: string | null; errorMessage: string | null }[]
  jobs: { total: number; queued: number; running: number; succeeded: number; failed: number; cancelled: number }
  progress: { done: number; total: number; finished: boolean }; rejected: number; duplicates: number
}
export interface Artifact {
  id: string; workId: string; parentArtifactId: string | null; kind: 'authorized_copy' | 'metadata_copy'; filename: string; mime: string; sha256: string
  sourceSha256: string; sizeBytes: number; params: Record<string, any>; authorization: Record<string, any>; createdAt: string; downloadUrl: string
}
export interface ReadbackRow { field: string; expected: string; actual: string | null; status: 'match' | 'mismatch' | 'missing'; reason: string }
export interface Readback {
  id: string; artifactId: string; reader: string; readerVersion: string; fileSha256: string | null; status: 'match' | 'mismatch' | 'absent' | 'error'
  rows: ReadbackRow[]; checks: Record<string, any>; rawTagCount: number; errorCode: string | null; errorMessage: string | null; elapsedMs: number; createdAt: string
}
export interface Source {
  id: string; workId: string; sourceCategory: string; creationMethod: string; licenseScope: string; rightsHolder: string | null; registrant: string
  contactMasked: string; registeredOn: string; linkedArtifact: { id: string; filename: string; sha256: string } | null; note: string | null
  evidence: { id: string; filename: string; mime: string; sha256: string; sizeBytes: number; downloadUrl: string }[]; updatedAt: string
}

export const STATUS_TEXT: Record<string, string> = {
  detected: '已检出', review: '待复核', not_detected: '未检出', confirmed_present: '已检出', confirmed_absent: '未检出',
  queued: '排队中', processing: '检测中', failed: '处理失败', cancelled: '已取消',
}

export function errText(e: unknown): string {
  if (e instanceof ApiError) return `${e.message}${e.requestId ? `（requestId ${e.requestId}）` : ''}`
  return (e as Error)?.message || String(e)
}

// ---------------- SAIG (external large model, optional; every paid call needs explicit consent) ----------------
export interface Consent { externalUpload: boolean; cost: boolean }
export type LlmState = 'not_configured' | 'available' | 'upstream_error' | 'configured'
export interface LlmStatus {
  state: LlmState; label: string; keyConfigured: boolean; host: string | null; textModel: string | null; visionModel: string | null
  timeoutSeconds?: number; maxConcurrency?: number; ratePerMinute?: number; maxRetries?: number; maxRepairs?: number
  probe?: { ok: boolean; checkedAt: string; latencyMs?: number; textModelListed?: boolean; visionModelListed?: boolean; errorCode?: string; message?: string } | null
  lastCall?: { purpose: string; model: string; status: 'ok' | 'error'; errorCode: string | null; latencyMs: number | null; upstreamRequestId: string | null; createdAt: string } | null
  note?: string
}
export interface PingResult { sent: string; reply: string; ok: boolean; model: string; latencyMs: number; attempts: number; upstreamRequestId: string | null; requestId: string; path: string }
export interface SeenLabel { text: string; location: string; confidence: number }
export interface SecondOpinion {
  id: string; workId: string; batchId: string | null; status: 'queued' | 'running' | 'ok' | 'failed'; model: string | null; imageSha256: string
  sentBytes: number | null; sentSha256: string | null; errorCode: string | null; createdAt: string; finishedAt: string | null; note: string
  result: null | { hasVisibleLabel: boolean; labels: SeenLabel[]; explanation: string; prediction: 'visible' | 'absent'; topLocation: string | null
    meta: { model: string; repairs: number; latencyMs: number; upstreamRequestId: string | null; source: string; disclaimer: string; guardDropped: { reason: string; excerpt: string }[] } }
  error: null | { code: string; message: string; requestId?: string }
}
export interface OpinionList {
  items: SecondOpinion[]; counts: Record<'queued' | 'running' | 'ok' | 'failed', number>; enabled: boolean; configured: boolean; host: string | null
  eligibility?: { eligible: boolean; reason: string; effectiveStatus: string }
}
export interface AssistResult {
  threadId: string; kind: 'review_note' | 'source_summary'; turn: number; maxTurns: number; question: string | null
  result: { summary: string; points: string[]; uncertainties: string[] }; guardDropped: { reason: string; excerpt: string }[]
  model: string; repairs: number; latencyMs: number; upstreamRequestId: string | null; at: string; disclaimer: string; source: string
}
