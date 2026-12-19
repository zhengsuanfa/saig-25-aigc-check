import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Link, useNavigate, useLocation } from 'react-router-dom'
import { ScanSearch, Images, FolderClosed, CircleHelp, ChevronDown, Info, Gavel } from 'lucide-react'
import { activeRole, ensureSession, setActiveRole, storedSession, errText, type SessionInfo } from '../api'

export function useSession() {
  const role = activeRole()
  const [session, setSession] = useState<SessionInfo | null>(storedSession(role))
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setError(null)
    if (role === 'judge' && !storedSession('judge')) {
      setError('当前没有评委演示会话，请先到评委页创建演示空间')
      return
    }
    ensureSession(role)
      .then((s) => alive && setSession(s))
      .catch((e) => alive && setError(errText(e)))
    return () => { alive = false }
  }, [role, tick])
  return { session, role, error, retry: () => setTick((t) => t + 1) }
}

export function Shell({ children }: { children: ReactNode }) {
  const { session, role, error, retry } = useSession()
  const [menu, setMenu] = useState(false)
  const nav = useNavigate()
  const loc = useLocation()
  useEffect(() => setMenu(false), [loc.pathname])
  const switchTo = (r: 'operator' | 'judge') => {
    setActiveRole(r)
    nav(r === 'judge' ? '/?space=demo' : '/')
    window.location.reload()
  }
  const label = role === 'judge' ? `演示空间 ${session?.demoCode || ''}` : '本机操作员'
  return (
    <div className="shell">
      <aside className="sidebar" aria-label="主导航">
        <Link to="/" className="brand" aria-label="印核 首页">
          <img src="/assets/logo.png" alt="" />
          <span>印核</span>
        </Link>
        <div className="nav-label">工作台</div>
        <NavLink to="/" end className={({ isActive }) => `nav-item ${isActive || loc.pathname.startsWith('/works') ? 'active' : ''}`}>
          <ScanSearch size={26} aria-hidden /> 批量检查
        </NavLink>
        <NavLink to="/archive" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
          <Images size={26} aria-hidden /> 作品档案
        </NavLink>
        <div className="nav-sep" />
        <div className="nav-label recent">最近项目</div>
        <NavLink to="/" end className="nav-item recent" title={session?.workspaceName}>
          <FolderClosed size={26} aria-hidden /> <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{session?.workspaceName || '…'}</span>
        </NavLink>
        <div className="sidebar-bottom" style={{ position: 'relative' }}>
          <NavLink to="/help" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} style={{ fontWeight: 500 }}>
            <CircleHelp size={24} aria-hidden /> 帮助中心
          </NavLink>
          <button className="user-chip" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)} data-testid="user-chip">
            <span className="avatar" aria-hidden>{role === 'judge' ? '评' : '操'}</span>
            <span className="grow">
              <span className="who" style={{ display: 'block' }}>{label}</span>
              <span className="sub">{session ? `${session.workspaceName}` : '连接中…'}</span>
            </span>
            <ChevronDown size={20} aria-hidden />
          </button>
          {menu && (
            <div className="menu" role="menu">
              {role === 'judge' ? (
                <button role="menuitem" onClick={() => switchTo('operator')}>切换到本机作品库</button>
              ) : storedSession('judge') ? (
                <button role="menuitem" onClick={() => switchTo('judge')}>切换到评委演示空间</button>
              ) : null}
              <Link role="menuitem" to="/judge"><Gavel size={14} style={{ verticalAlign: -2 }} /> 评委页</Link>
              <Link role="menuitem" to="/help">使用说明与依据</Link>
            </div>
          )}
        </div>
      </aside>
      <main className="main" id="main">
        {role === 'judge' && (
          <div className="demo-banner" data-testid="demo-banner">
            <Info size={16} aria-hidden /> 正在使用评委演示空间 {session?.demoCode}（隔离数据，可在评委页一键重置）。
            <Link to="/judge">返回评委页</Link>
          </div>
        )}
        {error ? (
          <div className="alert error" role="alert" style={{ margin: '20px 0' }}>
            <span className="grow">无法建立会话：{error}</span>
            {role === 'judge' ? <Link className="btn sm" to="/judge">去评委页</Link> : <button className="btn sm" onClick={retry}>重试</button>}
          </div>
        ) : session ? children : <div className="empty" aria-busy="true">正在连接本地服务…</div>}
      </main>
    </div>
  )
}

export function PageHeader({ title, crumb, actions }: { title: string; crumb?: ReactNode; actions?: ReactNode }) {
  const role = activeRole()
  const s = storedSession(role)
  return (
    <header className="page-header">
      <img className="illus" src="/assets/folder.png" alt="" aria-hidden />
      <div style={{ minWidth: 0 }}>
        <h1>{title}</h1>
        <div className="crumb">
          <span>{s?.workspaceName || '本地作品库'}</span>
          {crumb && <><span className="slash">/</span>{crumb}</>}
        </div>
      </div>
      {actions && <div className="header-actions">{actions}</div>}
    </header>
  )
}

export function FootNote({ right = '检测与登记 · 不作为版权认定' }: { right?: string }) {
  return (
    <div className="card-footer">
      <span className="left"><Info size={20} aria-hidden /> 未检出不代表非 AI 生成</span>
      <span className="muted">{right}</span>
    </div>
  )
}
